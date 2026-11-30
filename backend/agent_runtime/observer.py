"""Observer Graph execution, proposal validation, and SQLite FIFO Worker for HerbLens PR #4A.

Architecture & safety invariants:
1. Main Graph NEVER waits for Observer LLM calls; it only inserts `ObserverJob(status='pending')`.
2. `ObserverWorker` runs out-of-band (`manage.py run_observer_worker`), enforcing:
   - Stale `running` job recovery (`recover_stale_jobs`)
   - Per-session strict FIFO ordering (`turn_seq=1` must finish before `turn_seq=2` is claimed)
   - Atomic compare-and-swap job claiming (`status='pending' -> 'running'` with `worker_token`)
   - Finite retries (`attempts < max_attempts -> 'pending'`, else `'failed'`)
3. AI proposes, Django validates & commits (`apply_observer_proposals`):
   - Enforces session ownership on every `target_item_id`
   - Hard-blocks `pending_discussion` (or any non-`formal_decision` mutation) from overwriting,
     superseding, archiving, or deleting an active `formal_decision`
   - Records `ContextSourceLink(context_item, turn)` provenance for every created/updated item.
"""

from __future__ import annotations

import asyncio
import json
import secrets
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Sequence

from asgiref.sync import sync_to_async
from django.db import transaction
from django.db.models import Exists, F, OuterRef
from django.utils import timezone
from pydantic_ai.models import Model

from agent_runtime.agents.observer_agent import create_observer_agent
from agent_runtime.conversation_service import resolve_active_model_bundle
from agent_runtime.models import (
    ChatContextItem,
    ChatSession,
    ChatTurn,
    ContextSourceLink,
    ObserverJob,
)
from agent_runtime.schemas import ContextMutationProposal, ObserverOutput
from agent_runtime.streaming import redact_sensitive_text


DEFAULT_OBSERVER_STALE_SECONDS = 180
VALID_CONTEXT_ITEM_TYPES = frozenset(choice for choice, _ in ChatContextItem.ItemType.choices)


def _generate_context_item_id() -> str:
    return f"ctx-{secrets.token_urlsafe(12)}"


@dataclass
class ProposalApplicationResult:
    """Summary of validated mutations applied for a single ObserverJob."""

    applied_count: int = 0
    blocked_count: int = 0
    created_item_ids: list[str] = field(default_factory=list)
    updated_item_ids: list[str] = field(default_factory=list)
    audit_notes: list[str] = field(default_factory=list)


def _add_or_dedup_context_item(
    *,
    session: ChatSession,
    turn: ChatTurn,
    item_type: str,
    content: str,
) -> tuple[ChatContextItem, bool]:
    existing = ChatContextItem.objects.filter(
        session=session,
        status=ChatContextItem.Status.ACTIVE,
        item_type=item_type,
        content=content,
    ).first()
    if existing is not None:
        ContextSourceLink.objects.get_or_create(context_item=existing, turn=turn)
        return existing, False

    created = ChatContextItem.objects.create(
        item_id=_generate_context_item_id(),
        session=session,
        item_type=item_type,
        content=content,
        status=ChatContextItem.Status.ACTIVE,
    )
    ContextSourceLink.objects.create(context_item=created, turn=turn)
    return created, True


def apply_observer_proposals(
    *,
    session: ChatSession,
    turn: ChatTurn,
    proposals: Sequence[ContextMutationProposal],
) -> ProposalApplicationResult:
    """Validate and apply Observer proposals inside the caller's DB transaction."""
    summary = ProposalApplicationResult()

    for proposal in proposals:
        op = proposal.op
        if op == "NO_OP":
            continue

        clean_content = (proposal.content or "").strip()
        clean_type = (proposal.item_type or "").strip()
        target_id = (proposal.target_item_id or "").strip()

        if op == "ADD":
            if clean_type not in VALID_CONTEXT_ITEM_TYPES or not clean_content:
                summary.blocked_count += 1
                summary.audit_notes.append("rejected_invalid_add")
                continue
            item, is_new = _add_or_dedup_context_item(
                session=session,
                turn=turn,
                item_type=clean_type,
                content=clean_content,
            )
            if is_new:
                summary.applied_count += 1
                summary.created_item_ids.append(item.item_id)
            continue

        if not target_id:
            summary.blocked_count += 1
            summary.audit_notes.append(f"rejected_{op.lower()}_missing_target")
            continue

        target = ChatContextItem.objects.filter(
            session=session,
            item_id=target_id,
        ).first()
        if target is None or target.status != ChatContextItem.Status.ACTIVE:
            summary.blocked_count += 1
            summary.audit_notes.append(f"rejected_{op.lower()}_target_not_active:{target_id}")
            continue

        # ----------------------------------------------------------------------
        # Hard Guard: Protect active `formal_decision` items from being overwritten,
        # downgraded, archived, or deleted by `pending_discussion` or casual ops!
        # Only an explicit `SUPERSEDE` producing a new `formal_decision` may replace one.
        # ----------------------------------------------------------------------
        if target.item_type == ChatContextItem.ItemType.FORMAL_DECISION:
            is_valid_formal_supersede = (
                op == "SUPERSEDE"
                and clean_type == ChatContextItem.ItemType.FORMAL_DECISION
                and bool(clean_content)
            )
            if not is_valid_formal_supersede:
                summary.blocked_count += 1
                summary.audit_notes.append(
                    f"blocked_formal_decision_mutation:{target.item_id}:{op}:{clean_type or 'none'}"
                )
                # If Observer discovered a new `pending_discussion`, preserve `formal_decision`
                # untouched and record the `pending_discussion` as a separate item!
                if clean_type == ChatContextItem.ItemType.PENDING_DISCUSSION and clean_content:
                    sep_item, is_new = _add_or_dedup_context_item(
                        session=session,
                        turn=turn,
                        item_type=ChatContextItem.ItemType.PENDING_DISCUSSION,
                        content=clean_content,
                    )
                    if is_new:
                        summary.applied_count += 1
                        summary.created_item_ids.append(sep_item.item_id)
                continue

        if op == "UPDATE":
            effective_type = clean_type or target.item_type
            if effective_type not in VALID_CONTEXT_ITEM_TYPES or not clean_content:
                summary.blocked_count += 1
                summary.audit_notes.append(f"rejected_invalid_update:{target.item_id}")
                continue
            target.item_type = effective_type
            target.content = clean_content
            target.save(update_fields=["item_type", "content", "updated_at"])
            ContextSourceLink.objects.get_or_create(context_item=target, turn=turn)
            summary.applied_count += 1
            summary.updated_item_ids.append(target.item_id)

        elif op == "SUPERSEDE":
            effective_type = clean_type or target.item_type
            if effective_type not in VALID_CONTEXT_ITEM_TYPES or not clean_content:
                summary.blocked_count += 1
                summary.audit_notes.append(f"rejected_invalid_supersede:{target.item_id}")
                continue
            replacement = ChatContextItem.objects.create(
                item_id=_generate_context_item_id(),
                session=session,
                item_type=effective_type,
                content=clean_content,
                status=ChatContextItem.Status.ACTIVE,
            )
            ContextSourceLink.objects.create(context_item=replacement, turn=turn)
            target.status = ChatContextItem.Status.SUPERSEDED
            target.superseded_by = replacement
            target.save(update_fields=["status", "superseded_by", "updated_at"])
            summary.applied_count += 1
            summary.created_item_ids.append(replacement.item_id)
            summary.updated_item_ids.append(target.item_id)

        elif op == "ARCHIVE":
            target.status = ChatContextItem.Status.ARCHIVED
            target.save(update_fields=["status", "updated_at"])
            ContextSourceLink.objects.get_or_create(context_item=target, turn=turn)
            summary.applied_count += 1
            summary.updated_item_ids.append(target.item_id)

        elif op == "DELETE":
            target.status = ChatContextItem.Status.DELETED
            target.save(update_fields=["status", "updated_at"])
            ContextSourceLink.objects.get_or_create(context_item=target, turn=turn)
            summary.applied_count += 1
            summary.updated_item_ids.append(target.item_id)

    return summary


def build_observer_prompt(
    *,
    active_items: list[dict[str, str]],
    prior_turns: list[dict[str, str]],
    target_turn: ChatTurn,
) -> str:
    """Format structured Observer input for one target ChatTurn."""
    items_json = json.dumps(active_items, ensure_ascii=False, indent=2) if active_items else "[]"
    prior_lines: list[str] = []
    for pt in prior_turns:
        prior_lines.append(
            f"- [Turn #{pt['seq']}] 用户：{pt['user_text']}\n  助手：{pt['assistant_text']}"
        )
    prior_block = "\n".join(prior_lines) if prior_lines else "（无前序轮次）"

    return (
        "请审阅以下会话上下文与本轮最新对话，输出本轮增量 `ObserverOutput`。\n\n"
        f"【当前会话活跃 ChatContextItem 列表（JSON）】\n{items_json}\n\n"
        f"【近期前序对话摘要（仅供衔接指代）】\n{prior_block}\n\n"
        f"【本轮待观察对话（Turn #{target_turn.seq} / mode={target_turn.mode}）】\n"
        f"用户：{target_turn.user_text}\n"
        f"助手：{target_turn.assistant_text}\n"
    )


def recover_stale_observer_jobs(*, stale_seconds: int = DEFAULT_OBSERVER_STALE_SECONDS) -> int:
    """Recover `running` ObserverJobs whose worker timed out or crashed."""
    now = timezone.now()
    cutoff = now - timedelta(seconds=max(5, int(stale_seconds)))
    stale_jobs = list(
        ObserverJob.objects.filter(
            status=ObserverJob.Status.RUNNING,
            claimed_at__lt=cutoff,
        )
    )
    recovered = 0
    for job in stale_jobs:
        with transaction.atomic():
            fresh = ObserverJob.objects.select_for_update().filter(
                pk=job.pk,
                status=ObserverJob.Status.RUNNING,
                claimed_at__lt=cutoff,
            ).first()
            if fresh is None:
                continue
            if fresh.attempts < fresh.max_attempts:
                fresh.status = ObserverJob.Status.PENDING
                fresh.worker_token = ""
                fresh.claimed_at = None
                fresh.last_error = "Recovered from stale running timeout"
                fresh.save(
                    update_fields=["status", "worker_token", "claimed_at", "last_error", "updated_at"]
                )
            else:
                fresh.status = ObserverJob.Status.FAILED
                fresh.worker_token = ""
                fresh.completed_at = now
                fresh.last_error = "Exceeded max_attempts after stale running timeout"
                fresh.save(
                    update_fields=[
                        "status",
                        "worker_token",
                        "completed_at",
                        "last_error",
                        "updated_at",
                    ]
                )
            recovered += 1
    return recovered


def claim_next_eligible_observer_job() -> tuple[ObserverJob, str] | None:
    """Atomically claim the next pending ObserverJob respecting per-session FIFO ordering."""
    earlier_unfinished = ObserverJob.objects.filter(
        session_id=OuterRef("session_id"),
        turn_seq__lt=OuterRef("turn_seq"),
        status__in=[ObserverJob.Status.PENDING, ObserverJob.Status.RUNNING],
    )
    candidate_ids = list(
        ObserverJob.objects.filter(status=ObserverJob.Status.PENDING)
        .annotate(has_earlier_unfinished=Exists(earlier_unfinished))
        .filter(has_earlier_unfinished=False)
        .order_by("turn_seq", "id")
        .values_list("pk", flat=True)[:10]
    )

    for cand_pk in candidate_ids:
        worker_token = secrets.token_hex(16)
        now = timezone.now()
        with transaction.atomic():
            cand = ObserverJob.objects.filter(
                pk=cand_pk,
                status=ObserverJob.Status.PENDING,
            ).first()
            if cand is None:
                continue
            # Double-check FIFO inside transaction before claiming.
            blocked_by_earlier = ObserverJob.objects.filter(
                session_id=cand.session_id,
                turn_seq__lt=cand.turn_seq,
                status__in=[ObserverJob.Status.PENDING, ObserverJob.Status.RUNNING],
            ).exists()
            if blocked_by_earlier:
                continue

            claimed = ObserverJob.objects.filter(
                pk=cand.pk,
                status=ObserverJob.Status.PENDING,
            ).update(
                status=ObserverJob.Status.RUNNING,
                worker_token=worker_token,
                claimed_at=now,
                attempts=F("attempts") + 1,
                updated_at=now,
            )
            if claimed == 1:
                job = ObserverJob.objects.select_related("session", "target_turn").get(pk=cand.pk)
                return job, worker_token

    return None


@sync_to_async(thread_sensitive=True)
def _load_job_observation_inputs(job_pk: int) -> tuple[ObserverJob, str]:
    job = ObserverJob.objects.select_related("session", "target_turn").get(pk=job_pk)
    active_items = [
        {
            "item_id": item.item_id,
            "item_type": item.item_type,
            "content": item.content,
        }
        for item in job.session.context_items.filter(
            status=ChatContextItem.Status.ACTIVE
        ).order_by("id")
    ]
    prior_turns_qs = (
        ChatTurn.objects.filter(session=job.session, seq__lt=job.turn_seq)
        .order_by("-seq")[:2]
    )
    prior_turns = [
        {
            "seq": str(t.seq),
            "user_text": t.user_text,
            "assistant_text": t.assistant_text,
        }
        for t in reversed(list(prior_turns_qs))
    ]
    prompt = build_observer_prompt(
        active_items=active_items,
        prior_turns=prior_turns,
        target_turn=job.target_turn,
    )
    # Refresh after reading all inputs so newer context cannot escape its session restriction.
    job.session.refresh_from_db(fields=["requires_local_model"])
    return job, prompt


@sync_to_async(thread_sensitive=True)
def _commit_observer_job_success(
    *,
    job_pk: int,
    worker_token: str,
    output: ObserverOutput,
) -> ObserverJob | None:
    now = timezone.now()
    with transaction.atomic():
        job = (
            ObserverJob.objects.select_for_update()
            .select_related("session", "target_turn")
            .filter(pk=job_pk, status=ObserverJob.Status.RUNNING, worker_token=worker_token)
            .first()
        )
        if job is None:
            return None

        result = apply_observer_proposals(
            session=job.session,
            turn=job.target_turn,
            proposals=output.proposals,
        )
        if job.turn_seq > job.session.last_observed_turn_seq:
            ChatSession.objects.filter(pk=job.session.pk).update(
                last_observed_turn_seq=job.turn_seq,
                updated_at=now,
            )

        final_status = (
            ObserverJob.Status.SUCCEEDED if result.applied_count > 0 else ObserverJob.Status.NO_OP
        )
        job.status = final_status
        job.worker_token = ""
        job.completed_at = now
        job.proposals_json = [p.model_dump() for p in output.proposals]
        job.last_error = "; ".join(result.audit_notes)[:500] if result.audit_notes else ""
        job.save(
            update_fields=[
                "status",
                "worker_token",
                "completed_at",
                "proposals_json",
                "last_error",
                "updated_at",
            ]
        )
        return job


@sync_to_async(thread_sensitive=True)
def _record_observer_job_failure(
    *,
    job_pk: int,
    worker_token: str,
    error_text: str,
) -> ObserverJob | None:
    now = timezone.now()
    safe_err = redact_sensitive_text(error_text)[:450]
    with transaction.atomic():
        job = (
            ObserverJob.objects.select_for_update()
            .filter(pk=job_pk, status=ObserverJob.Status.RUNNING, worker_token=worker_token)
            .first()
        )
        if job is None:
            return None

        if job.attempts < job.max_attempts:
            job.status = ObserverJob.Status.PENDING
            job.worker_token = ""
            job.claimed_at = None
            job.last_error = safe_err
            job.save(
                update_fields=["status", "worker_token", "claimed_at", "last_error", "updated_at"]
            )
        else:
            job.status = ObserverJob.Status.FAILED
            job.worker_token = ""
            job.completed_at = now
            job.last_error = safe_err
            job.save(
                update_fields=[
                    "status",
                    "worker_token",
                    "completed_at",
                    "last_error",
                    "updated_at",
                ]
            )
        return job


class ObserverWorker:
    """Independent worker claiming and processing SQLite `ObserverJob` rows in FIFO order."""

    def __init__(
        self,
        *,
        observer_model: Model | None = None,
        stale_seconds: int = DEFAULT_OBSERVER_STALE_SECONDS,
    ) -> None:
        self._explicit_observer_model = observer_model
        self._stale_seconds = stale_seconds

    def _resolve_model(self) -> tuple[Model, object, bool]:
        if self._explicit_observer_model is not None:
            return self._explicit_observer_model, None, True
        bundle = resolve_active_model_bundle()
        return bundle.effective_observer_model, bundle.model_settings, bundle.is_remote_model

    async def process_one_claimed(self, job: ObserverJob, worker_token: str) -> ObserverJob | None:
        try:
            loaded_job, prompt = await _load_job_observation_inputs(job.pk)
            model, model_settings, is_remote = self._resolve_model()
            if loaded_job.session.requires_local_model and is_remote:
                return await _commit_observer_job_success(
                    job_pk=job.pk, worker_token=worker_token, output=ObserverOutput()
                )
            agent = create_observer_agent(model)
            run_result = await agent.run(prompt, model_settings=model_settings)  # type: ignore[arg-type]
            return await _commit_observer_job_success(
                job_pk=job.pk,
                worker_token=worker_token,
                output=run_result.output,
            )
        except Exception as exc:
            return await _record_observer_job_failure(
                job_pk=job.pk,
                worker_token=worker_token,
                error_text=f"{type(exc).__name__}: {exc}",
            )

    def run_once_sync(self, *, max_jobs: int = 50) -> dict[str, int]:
        """Recover stale jobs and process up to `max_jobs` eligible pending jobs synchronously."""
        recovered = recover_stale_observer_jobs(stale_seconds=self._stale_seconds)
        processed = 0
        succeeded = 0
        no_op = 0
        retried_or_failed = 0

        for _ in range(max(1, int(max_jobs))):
            claimed = claim_next_eligible_observer_job()
            if claimed is None:
                break
            job, token = claimed
            updated_job = asyncio.run(self.process_one_claimed(job, token))
            processed += 1
            if updated_job is not None:
                if updated_job.status == ObserverJob.Status.SUCCEEDED:
                    succeeded += 1
                elif updated_job.status == ObserverJob.Status.NO_OP:
                    no_op += 1
                else:
                    retried_or_failed += 1

        return {
            "recovered": recovered,
            "processed": processed,
            "succeeded": succeeded,
            "no_op": no_op,
            "retried_or_failed": retried_or_failed,
        }
