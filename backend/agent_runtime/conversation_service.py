"""Core Pydantic AI conversation service managing ownership, 4-stage lifecycle, safety, and SSE."""

from __future__ import annotations

import asyncio
import json
import secrets
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

from asgiref.sync import sync_to_async
from django.conf import settings
from django.db import transaction
from django.db.models import F, Q
from django.utils import timezone
from pydantic_ai.messages import (
    FunctionToolCallEvent,
    FunctionToolResultEvent,
    ModelMessage,
    ModelRequest,
    ModelResponse,
    PartDeltaEvent,
    PartStartEvent,
    TextPart,
    TextPartDelta,
    ThinkingPart,
    ThinkingPartDelta,
    UserPromptPart,
)

from agent_runtime.agents import (
    create_consultation_agent,
    create_convergence_agent,
    create_report_agent,
)
from agent_runtime.dependencies import ConsultationStage, HerbLensDeps
from agent_runtime.history import (
    deserialize_messages,
    extract_dialogue_transcript,
    serialize_messages,
)
from agent_runtime.knowledge_retrieval import KnowledgeRetrievalService
from agent_runtime.model_provider import ModelBundle, build_model_bundle
from agent_runtime.models import ChatSession, ConsultationArtifact
from agent_runtime.safety import (
    build_emergency_guidance_text,
    check_emergency_signals,
    check_user_stop_intent,
)
from agent_runtime.schemas import (
    ConsultationReport,
    ConvergenceAssessment,
    ReportNarrativeFields,
    ground_convergence_assessment,
)
from agent_runtime.streaming import (
    SessionBusyError,
    SessionLockLostError,
    SessionNotFoundError,
    format_sse,
    sanitize_error_for_client,
    tool_status_label,
)


STALE_LOCK_MINUTES = 5

# Optional test-only override registry allowing Django AsyncClient tests to inject FunctionModels
# cleanly without modifying environment variables or leaking between test cases.
_TEST_MODEL_BUNDLE_OVERRIDE: ModelBundle | None = None
_TEST_RETRIEVAL_OVERRIDE: KnowledgeRetrievalService | None = None

# In-process fencing tracker: session_id -> active lock_token (cleared only by token match).
_IN_PROCESS_ACTIVE_LOCKS: dict[str, str] = {}


@contextmanager
def override_runtime_dependencies(
    *,
    model_bundle: ModelBundle | None = None,
    retrieval_service: KnowledgeRetrievalService | None = None,
) -> Iterator[None]:
    """Context manager for injecting deterministic models/backends in Django view tests."""
    global _TEST_MODEL_BUNDLE_OVERRIDE, _TEST_RETRIEVAL_OVERRIDE
    prev_bundle = _TEST_MODEL_BUNDLE_OVERRIDE
    prev_retrieval = _TEST_RETRIEVAL_OVERRIDE
    _TEST_MODEL_BUNDLE_OVERRIDE = model_bundle
    _TEST_RETRIEVAL_OVERRIDE = retrieval_service
    try:
        yield
    finally:
        _TEST_MODEL_BUNDLE_OVERRIDE = prev_bundle
        _TEST_RETRIEVAL_OVERRIDE = prev_retrieval


def _generate_server_session_id() -> str:
    return f"cs-{secrets.token_urlsafe(18)}"


@sync_to_async(thread_sensitive=True)
def create_owned_session(*, owner_key: str, skill_name: str = "inquire-tree") -> ChatSession:
    """Issue a new server-generated session_id bound to owner_key."""
    if not owner_key:
        raise ValueError("owner_key is required to create a session")
    return ChatSession.objects.create(
        session_id=_generate_server_session_id(),
        owner_key=owner_key,
        skill_name=skill_name,
        stage=ConsultationStage.OPENING,
    )


@sync_to_async(thread_sensitive=True)
def _acquire_session_lock(
    *,
    owner_key: str,
    session_id: str | None,
    skill_name: str,
) -> tuple[ChatSession, str]:
    """Claim exclusive turn-processing lock with a fresh fencing lock_token.

    - If `session_id` is None/empty, creates a new server-issued session bound to `owner_key`.
    - If `session_id` is provided, requires an existing session with matching `owner_key`,
      otherwise raises SessionNotFoundError (preventing cross-client access or ID pre-claiming).
    """
    if not owner_key:
        raise SessionNotFoundError("Missing session owner identity.")

    now = timezone.now()
    stale_cutoff = now - timedelta(minutes=STALE_LOCK_MINUTES)
    lock_token = secrets.token_hex(16)

    if not session_id:
        session = ChatSession.objects.create(
            session_id=_generate_server_session_id(),
            owner_key=owner_key,
            skill_name=skill_name,
            stage=ConsultationStage.OPENING,
            is_processing=True,
            processing_started_at=now,
            lock_token=lock_token,
        )
        return session, lock_token

    exists = ChatSession.objects.filter(session_id=session_id, owner_key=owner_key).exists()
    if not exists:
        raise SessionNotFoundError(f"Session {session_id!r} not found for caller.")

    claimed = (
        ChatSession.objects.filter(session_id=session_id, owner_key=owner_key)
        .filter(Q(is_processing=False) | Q(processing_started_at__lt=stale_cutoff))
        .update(
            is_processing=True,
            processing_started_at=now,
            lock_token=lock_token,
        )
    )
    if claimed == 0:
        raise SessionBusyError(f"Session {session_id!r} is currently processing another turn.")

    session = ChatSession.objects.get(session_id=session_id, owner_key=owner_key)
    return session, lock_token


@sync_to_async(thread_sensitive=True)
def _release_session_lock(session_id: str, *, lock_token: str) -> None:
    if not lock_token:
        return
    ChatSession.objects.filter(session_id=session_id, lock_token=lock_token).update(
        is_processing=False,
        processing_started_at=None,
        lock_token="",
    )


@sync_to_async(thread_sensitive=True)
def _persist_session_state(
    session_id: str,
    *,
    lock_token: str,
    stage: str,
    messages_json: str,
    loaded_references: list[str],
    citations: list[str],
    emergency_triggered: bool,
    emergency_reason: str,
    user_stopped: bool,
    convergence_json: dict[str, Any] | None = None,
    update_convergence: bool = False,
) -> None:
    fields: dict[str, Any] = {
        "stage": stage,
        "messages_json": messages_json,
        "loaded_references": loaded_references,
        "citations": citations,
        "emergency_triggered": emergency_triggered,
        "emergency_reason": emergency_reason,
        "user_stopped": user_stopped,
        "version": F("version") + 1,
        "updated_at": timezone.now(),
    }
    if update_convergence:
        fields["convergence_json"] = convergence_json

    updated = ChatSession.objects.filter(
        session_id=session_id,
        lock_token=lock_token,
    ).update(**fields)
    if updated == 0:
        raise SessionLockLostError(f"Lock token lost before persisting session {session_id!r}.")


@sync_to_async(thread_sensitive=True)
def _save_artifact_and_mark_report_generated(
    session_id: str,
    *,
    lock_token: str,
    messages_json: str,
    loaded_references: list[str],
    citations: list[str],
    user_stopped: bool,
    assessment: ConvergenceAssessment,
    report: ConsultationReport,
) -> int:
    """Atomically verify fencing token + non-emergency, update session, and create artifact."""
    with transaction.atomic():
        updated = ChatSession.objects.filter(
            session_id=session_id,
            lock_token=lock_token,
            emergency_triggered=False,
        ).update(
            stage=ConsultationStage.REPORT_GENERATED,
            messages_json=messages_json,
            loaded_references=loaded_references,
            citations=citations,
            emergency_triggered=False,
            emergency_reason="",
            user_stopped=user_stopped,
            convergence_json=assessment.model_dump(),
            version=F("version") + 1,
            updated_at=timezone.now(),
        )
        if updated == 0:
            raise SessionLockLostError(
                f"Lock token lost or emergency triggered before saving artifact for {session_id!r}."
            )
        session = ChatSession.objects.get(session_id=session_id)
        artifact = ConsultationArtifact.objects.create(
            session=session,
            convergence_mode=report.convergence_mode,
            convergence_json=assessment.model_dump(),
            report_json=report.model_dump(),
            report_markdown=report.to_markdown(),
        )
        return int(artifact.pk)


@sync_to_async(thread_sensitive=True)
def get_session_snapshot(session_id: str, *, owner_key: str) -> dict[str, Any] | None:
    """Return a clean read-only snapshot ONLY when session_id belongs to owner_key."""
    if not owner_key:
        return None
    session = ChatSession.objects.filter(session_id=session_id, owner_key=owner_key).first()
    if session is None:
        return None
    messages = deserialize_messages(session.messages_json)
    artifacts = [
        {
            "id": art.pk,
            "convergence_mode": art.convergence_mode,
            "convergence_assessment": art.convergence_json,
            "report": art.report_json,
            "report_markdown": art.report_markdown,
            "created_at": art.created_at.isoformat(),
        }
        for art in session.artifacts.order_by("id")
    ]
    return {
        "session_id": session.session_id,
        "skill_name": session.skill_name,
        "stage": session.stage,
        "version": session.version,
        "message_count": len(messages),
        "loaded_references": list(session.loaded_references or []),
        "citations": list(session.citations or []),
        "emergency_triggered": session.emergency_triggered,
        "emergency_reason": session.emergency_reason,
        "user_stopped": session.user_stopped,
        "convergence_assessment": session.convergence_json,
        "artifacts": artifacts,
    }


def _append_synthetic_turn(
    raw_history: list[ModelMessage],
    user_text: str,
    assistant_text: str,
) -> list[ModelMessage]:
    """Append a deterministic user/assistant pair to raw history without model calls."""
    return [
        *raw_history,
        ModelRequest(parts=[UserPromptPart(content=user_text)]),
        ModelResponse(parts=[TextPart(content=assistant_text)]),
    ]


class ConsultationService:
    """Orchestrates HerbLens's 4-stage TCM consultation over Pydantic AI + Django ORM."""

    def __init__(
        self,
        *,
        model_bundle: ModelBundle | None = None,
        retrieval_service: KnowledgeRetrievalService | None = None,
        skills_dir: Path | None = None,
    ) -> None:
        self._explicit_model_bundle = model_bundle
        self._explicit_retrieval = retrieval_service
        self._skills_dir = Path(skills_dir or settings.SKILLS_DIR).resolve()

    def _resolve_model_bundle(self) -> ModelBundle:
        if self._explicit_model_bundle is not None:
            return self._explicit_model_bundle
        if _TEST_MODEL_BUNDLE_OVERRIDE is not None:
            return _TEST_MODEL_BUNDLE_OVERRIDE
        return build_model_bundle()

    def _resolve_retrieval_service(self) -> KnowledgeRetrievalService:
        if self._explicit_retrieval is not None:
            return self._explicit_retrieval
        if _TEST_RETRIEVAL_OVERRIDE is not None:
            return _TEST_RETRIEVAL_OVERRIDE
        return KnowledgeRetrievalService()

    async def acquire_turn_session(
        self,
        *,
        owner_key: str,
        session_id: str | None = None,
        skill_name: str = "inquire-tree",
    ) -> tuple[ChatSession, str]:
        """Acquire exclusive fenced turn lock for an owned session (or issue a new one)."""
        session, lock_token = await _acquire_session_lock(
            owner_key=owner_key,
            session_id=session_id,
            skill_name=skill_name,
        )
        _IN_PROCESS_ACTIVE_LOCKS[session.session_id] = lock_token
        return session, lock_token

    async def release_turn_session(self, session_id: str, *, lock_token: str) -> None:
        try:
            await _release_session_lock(session_id, lock_token=lock_token)
        finally:
            if _IN_PROCESS_ACTIVE_LOCKS.get(session_id) == lock_token:
                _IN_PROCESS_ACTIVE_LOCKS.pop(session_id, None)

    async def stream_turn(
        self,
        *,
        session: ChatSession,
        lock_token: str,
        user_message: str,
        request_convergence: bool = False,
        generate_report: bool = False,
        stop_consultation: bool = False,
        force_report: bool = False,
    ) -> AsyncIterator[bytes]:
        """Execute one full SSE-streamed consultation turn with hard safety & 4-stage boundaries.

        Caller MUST have acquired `(session, lock_token)` via `acquire_turn_session()`.
        This generator ALWAYS releases `lock_token` in its `finally` block.
        """
        session_id = session.session_id
        raw_history = deserialize_messages(session.messages_json)
        updated_history: list[ModelMessage] = list(raw_history)
        emergency_persisted_in_turn = False

        deps = HerbLensDeps(
            session_id=session_id,
            skill_name=session.skill_name,
            skills_dir=self._skills_dir,
            retrieval_service=self._resolve_retrieval_service(),
            stage=session.stage,
            loaded_references=list(session.loaded_references or []),
            citations_collected=list(session.citations or []),
            emergency_triggered=session.emergency_triggered,
            emergency_reason=session.emergency_reason,
            user_stopped=session.user_stopped,
        )

        async def _persist_emergency_now(reason: str) -> None:
            nonlocal emergency_persisted_in_turn, updated_history
            guidance = build_emergency_guidance_text(reason)
            em_history = _append_synthetic_turn(updated_history, user_message, guidance)
            await _persist_session_state(
                session_id,
                lock_token=lock_token,
                stage=ConsultationStage.EMERGENCY_INTERRUPTED,
                messages_json=serialize_messages(em_history),
                loaded_references=deps.loaded_references,
                citations=deps.citations_collected,
                emergency_triggered=True,
                emergency_reason=reason,
                user_stopped=deps.user_stopped,
            )
            updated_history = em_history
            emergency_persisted_in_turn = True

        deps.on_emergency_persist = _persist_emergency_now

        try:
            # ------------------------------------------------------------------
            # Hard Gate 1: Independent server-side medical emergency check
            # (Runs BEFORE any model call; cannot be bypassed by prompts/retries)
            # ------------------------------------------------------------------
            safety_check = check_emergency_signals(user_message)
            if deps.emergency_triggered or safety_check.is_emergency:
                reason = deps.emergency_reason or safety_check.reason
                deps.emergency_triggered = True
                deps.emergency_reason = reason
                deps.stage = ConsultationStage.EMERGENCY_INTERRUPTED

                guidance = build_emergency_guidance_text(reason)
                await _persist_emergency_now(reason)
                yield format_sse("status", {"label": "检测到高风险线索，正在切换安全提示……"})
                yield format_sse("delta", {"text": guidance})
                yield format_sse(
                    "done",
                    {
                        "session_id": session_id,
                        "stage": deps.stage,
                        "emergency_triggered": True,
                        "user_stopped": deps.user_stopped,
                        "artifact_id": None,
                        "convergence_decision": None,
                        "citations": deps.citations_collected,
                        "loaded_references": deps.loaded_references,
                    },
                )
                return

            # ------------------------------------------------------------------
            # Check explicit user stop / report intent (negations take priority)
            # ------------------------------------------------------------------
            stop_check = check_user_stop_intent(
                user_message,
                explicit_stop=stop_consultation,
                explicit_generate_report=generate_report,
            )
            wants_convergence_or_report = bool(
                request_convergence or generate_report or stop_check.wants_report
            )
            deps.concluding_this_turn = wants_convergence_or_report

            # Already-stopped sessions MUST NOT blindly invoke the inquiry model on casual follow-ups.
            if deps.stage == ConsultationStage.STOPPED_BY_USER and not wants_convergence_or_report:
                already_stopped_reply = (
                    "本次常规问诊已按您的要求停止，不再继续追问。"
                    "如需基于已采集信息整理阶段性问诊报告，请明确说明“生成报告”；"
                    "如需重新开始新的问诊，请新建会话。"
                )
                updated_history = _append_synthetic_turn(raw_history, user_message, already_stopped_reply)
                await _persist_session_state(
                    session_id,
                    lock_token=lock_token,
                    stage=ConsultationStage.STOPPED_BY_USER,
                    messages_json=serialize_messages(updated_history),
                    loaded_references=deps.loaded_references,
                    citations=deps.citations_collected,
                    emergency_triggered=False,
                    emergency_reason="",
                    user_stopped=True,
                )
                yield format_sse("delta", {"text": already_stopped_reply})
                yield format_sse(
                    "done",
                    {
                        "session_id": session_id,
                        "stage": ConsultationStage.STOPPED_BY_USER,
                        "emergency_triggered": False,
                        "user_stopped": True,
                        "artifact_id": None,
                        "convergence_decision": None,
                        "citations": deps.citations_collected,
                        "loaded_references": deps.loaded_references,
                    },
                )
                return

            if stop_check.is_stop_request and not wants_convergence_or_report:
                deps.user_stopped = True
                deps.user_stop_reason = stop_check.reason
                deps.stage = ConsultationStage.STOPPED_BY_USER
                stop_reply = (
                    "好的，已按您的要求立即停止本次常规问诊，不再继续追问。"
                    "如需基于目前已收集的信息整理阶段性问诊报告，您可以随时告诉我。"
                )
                updated_history = _append_synthetic_turn(raw_history, user_message, stop_reply)
                await _persist_session_state(
                    session_id,
                    lock_token=lock_token,
                    stage=deps.stage,
                    messages_json=serialize_messages(updated_history),
                    loaded_references=deps.loaded_references,
                    citations=deps.citations_collected,
                    emergency_triggered=False,
                    emergency_reason="",
                    user_stopped=True,
                )
                yield format_sse("delta", {"text": stop_reply})
                yield format_sse(
                    "done",
                    {
                        "session_id": session_id,
                        "stage": deps.stage,
                        "emergency_triggered": False,
                        "user_stopped": True,
                        "artifact_id": None,
                        "convergence_decision": None,
                        "citations": deps.citations_collected,
                        "loaded_references": deps.loaded_references,
                    },
                )
                return

            bundle = self._resolve_model_bundle()
            # Outbound document policy: only allow `authorized_local` fulltext for verified local models.
            deps.allow_authorized_local_fulltext = not bundle.is_remote_model

            # ------------------------------------------------------------------
            # Stage 1 (Opening) / Stage 2 (Dynamic Inquiry) via run_stream_events()
            # Skip Stage 2 inquiry model if session is already stopped and user only asked for report.
            # ------------------------------------------------------------------
            skip_inquiry_for_stopped_report = (
                deps.stage == ConsultationStage.STOPPED_BY_USER and wants_convergence_or_report
            )

            if not skip_inquiry_for_stopped_report:
                consultation_agent = create_consultation_agent(bundle.consultation_model)
                emergency_short_circuited = False

                async with consultation_agent.run_stream_events(
                    user_message,
                    deps=deps,
                    message_history=raw_history,
                    model_settings=bundle.model_settings,
                ) as events:
                    async for event in events:
                        if isinstance(event, PartStartEvent):
                            if isinstance(event.part, ThinkingPart):
                                continue
                            if isinstance(event.part, TextPart) and event.part.content:
                                yield format_sse("delta", {"text": event.part.content})
                        elif isinstance(event, PartDeltaEvent):
                            if isinstance(event.delta, ThinkingPartDelta):
                                continue
                            if isinstance(event.delta, TextPartDelta) and event.delta.content_delta:
                                yield format_sse("delta", {"text": event.delta.content_delta})
                        elif isinstance(event, FunctionToolCallEvent):
                            yield format_sse("status", {"label": tool_status_label(event.part.tool_name)})
                        elif isinstance(event, FunctionToolResultEvent):
                            # If the model invoked trigger_emergency_interrupt, the tool ALREADY
                            # durably persisted emergency state to DB. Immediately terminate the
                            # routine loop and emit deterministic urgent guidance without relying
                            # on a second model response that could fail or time out.
                            if deps.emergency_triggered:
                                emergency_short_circuited = True
                                break

                    if not emergency_short_circuited:
                        new_msgs = list(events.new_messages())

                if emergency_short_circuited or deps.emergency_triggered:
                    deps.stage = ConsultationStage.EMERGENCY_INTERRUPTED
                    guidance = build_emergency_guidance_text(deps.emergency_reason)
                    if not emergency_persisted_in_turn:
                        await _persist_emergency_now(deps.emergency_reason)
                    yield format_sse("delta", {"text": guidance})
                    yield format_sse(
                        "done",
                        {
                            "session_id": session_id,
                            "stage": deps.stage,
                            "emergency_triggered": True,
                            "user_stopped": deps.user_stopped,
                            "artifact_id": None,
                            "convergence_decision": None,
                            "citations": deps.citations_collected,
                            "loaded_references": deps.loaded_references,
                        },
                    )
                    return

                # Preserve FULL unpruned raw history in DB by appending only new_messages()
                # onto the original raw_history (ProcessHistory only compacts model context).
                updated_history = [*raw_history, *new_msgs]

                if deps.user_stopped and not wants_convergence_or_report:
                    deps.stage = ConsultationStage.STOPPED_BY_USER
                elif deps.stage == ConsultationStage.OPENING:
                    deps.stage = ConsultationStage.DYNAMIC_INQUIRY

                await _persist_session_state(
                    session_id,
                    lock_token=lock_token,
                    stage=deps.stage,
                    messages_json=serialize_messages(updated_history),
                    loaded_references=deps.loaded_references,
                    citations=deps.citations_collected,
                    emergency_triggered=False,
                    emergency_reason="",
                    user_stopped=deps.user_stopped or stop_check.is_stop_request,
                )

            # ------------------------------------------------------------------
            # Stage 3: Independent Convergence Assessment (diagnosis-method.md)
            # ------------------------------------------------------------------
            should_run_convergence = bool(
                wants_convergence_or_report or deps.ready_for_convergence
            )
            artifact_id: int | None = None
            convergence_decision: str | None = None

            if should_run_convergence:
                yield format_sse("status", {"label": "正在进行专业收束判断……"})
                dialogue_transcript = extract_dialogue_transcript(updated_history)
                user_forced_stop = bool(stop_check.is_stop_request or deps.user_stopped or force_report)

                convergence_prompt = (
                    "请依据以上收束判断规范，对本次完整问诊记录执行独立的阶段 3 收束判断。\n\n"
                    f"【是否用户主动要求提前结束/强制收束】：{'是（应按用户主动停止或有限收束保留缺口，不再强行退回追问）' if user_forced_stop else '否（若存在重要且可取得的关键信息缺口，请将 decision 设为 need_more_inquiry 并给出单一补充问句）'}\n\n"
                    f"【纯对话问答记录（已剔除内部工具载荷与思考过程）】\n{dialogue_transcript}\n\n"
                    f"【前序检索命中的候选出处】：{'；'.join(deps.citations_collected) or '无（未查阅到本地已核验专业出处，professional_references 必须为 []）'}\n"
                    "请综合正面证据、反向证据、缺失信息与实际查阅到的专业知识依据输出严格校验的 ConvergenceAssessment。"
                )

                convergence_agent = create_convergence_agent(bundle.convergence_model)
                conv_result = await convergence_agent.run(
                    convergence_prompt,
                    deps=deps,
                    model_settings=bundle.model_settings,
                )

                # Hard Gate 3: Re-verify emergency state after Stage 3 review.
                if deps.emergency_triggered:
                    deps.stage = ConsultationStage.EMERGENCY_INTERRUPTED
                    guidance = build_emergency_guidance_text(deps.emergency_reason)
                    if not emergency_persisted_in_turn:
                        await _persist_emergency_now(deps.emergency_reason)
                    yield format_sse("status", {"label": "检测到高风险线索，正在切换安全提示……"})
                    yield format_sse("delta", {"text": "\n\n" + guidance})
                    yield format_sse(
                        "done",
                        {
                            "session_id": session_id,
                            "stage": deps.stage,
                            "emergency_triggered": True,
                            "user_stopped": deps.user_stopped,
                            "artifact_id": None,
                            "convergence_decision": None,
                            "citations": deps.citations_collected,
                            "loaded_references": deps.loaded_references,
                        },
                    )
                    return

                # Ground Stage 3 references strictly against actually retrieved citations.
                assessment: ConvergenceAssessment = ground_convergence_assessment(
                    conv_result.output,
                    deps.citations_collected,
                )
                if (stop_check.is_stop_request or deps.user_stopped) and assessment.convergence_mode == "正常收束":
                    assessment = assessment.model_copy(update={"convergence_mode": "用户主动停止"})

                convergence_decision = assessment.decision

                # Stage 3 -> Stage 2 Return Loop per diagnosis-method.md §5
                if assessment.decision == "need_more_inquiry" and not user_forced_stop:
                    deps.stage = ConsultationStage.DYNAMIC_INQUIRY
                    follow_up = assessment.suggested_follow_up_question.strip()
                    if follow_up:
                        updated_history = [
                            *updated_history,
                            ModelResponse(parts=[TextPart(content=follow_up)]),
                        ]
                    await _persist_session_state(
                        session_id,
                        lock_token=lock_token,
                        stage=deps.stage,
                        messages_json=serialize_messages(updated_history),
                        loaded_references=deps.loaded_references,
                        citations=deps.citations_collected,
                        emergency_triggered=False,
                        emergency_reason="",
                        user_stopped=deps.user_stopped,
                        convergence_json=assessment.model_dump(),
                        update_convergence=True,
                    )
                    if follow_up:
                        yield format_sse("delta", {"text": "\n\n" + follow_up})
                    yield format_sse(
                        "done",
                        {
                            "session_id": session_id,
                            "stage": deps.stage,
                            "emergency_triggered": False,
                            "user_stopped": deps.user_stopped,
                            "artifact_id": None,
                            "convergence_decision": convergence_decision,
                            "citations": deps.citations_collected,
                            "loaded_references": deps.loaded_references,
                        },
                    )
                    return

                # Persist grounded Stage 3 convergence result BEFORE invoking Stage 4 Report Agent.
                deps.stage = ConsultationStage.CONVERGENCE
                await _persist_session_state(
                    session_id,
                    lock_token=lock_token,
                    stage=deps.stage,
                    messages_json=serialize_messages(updated_history),
                    loaded_references=deps.loaded_references,
                    citations=deps.citations_collected,
                    emergency_triggered=False,
                    emergency_reason="",
                    user_stopped=deps.user_stopped or stop_check.is_stop_request,
                    convergence_json=assessment.model_dump(),
                    update_convergence=True,
                )

                # ------------------------------------------------------------------
                # Stage 4: Independent Structured Report Presentation (report-template.md)
                # ReportAgent generates ONLY Modules 1–5 narrative fields; Modules 6–7
                # are deterministically inherited from the grounded Stage 3 assessment.
                # ------------------------------------------------------------------
                should_generate_report = bool(
                    generate_report or stop_check.wants_report or not request_convergence
                )
                if should_generate_report and not deps.emergency_triggered:
                    yield format_sse("status", {"label": "正在整理问诊报告……"})
                    report_prompt = (
                        "请严格依据以下【纯对话问答记录】整理面向用户的事实记录栏目（ReportNarrativeFields：一～五及安全提示）。\n"
                        "第六、七模块（问诊小结、收束情况、证候倾向、专业依据与判断局限）将由服务端直接复用下方已校验的阶段 3 结果，你不需要也不得重新诊断。\n\n"
                        f"【纯对话问答记录（已剔除内部工具载荷与思考过程）】\n{dialogue_transcript}\n\n"
                        "【参考：已校验的阶段 3 收束关键事实与缺失项】\n"
                        f"{json.dumps({'key_facts': assessment.key_facts, 'pending_items': assessment.pending_items, 'unresolved_contradictions': assessment.unresolved_contradictions}, ensure_ascii=False, indent=2)}\n"
                    )
                    report_agent = create_report_agent(bundle.report_model)
                    report_result = await report_agent.run(
                        report_prompt,
                        deps=deps,
                        model_settings=bundle.model_settings,
                    )
                    narrative: ReportNarrativeFields = report_result.output
                    report = ConsultationReport.assemble_from_stage3(
                        assessment=assessment,
                        narrative=narrative,
                    )

                    # Atomically verify lock_token + non-emergency, create artifact, and mark stage.
                    artifact_id = await _save_artifact_and_mark_report_generated(
                        session_id,
                        lock_token=lock_token,
                        messages_json=serialize_messages(updated_history),
                        loaded_references=deps.loaded_references,
                        citations=deps.citations_collected,
                        user_stopped=deps.user_stopped or stop_check.is_stop_request,
                        assessment=assessment,
                        report=report,
                    )
                    deps.stage = ConsultationStage.REPORT_GENERATED
                    yield format_sse(
                        "report",
                        {
                            "artifact_id": artifact_id,
                            "convergence_assessment": assessment.model_dump(),
                            "report": report.model_dump(),
                            "report_markdown": report.to_markdown(),
                        },
                    )

            yield format_sse(
                "done",
                {
                    "session_id": session_id,
                    "stage": deps.stage,
                    "emergency_triggered": deps.emergency_triggered,
                    "user_stopped": deps.user_stopped or stop_check.is_stop_request,
                    "artifact_id": artifact_id,
                    "convergence_decision": convergence_decision,
                    "citations": deps.citations_collected,
                    "loaded_references": deps.loaded_references,
                },
            )
        except asyncio.CancelledError:
            # Emergency state (if triggered in tool) was ALREADY durably persisted inside tool call.
            raise
        except Exception as exc:
            # If emergency interrupt already fired before a subsequent model failure/timeout,
            # NEVER lose the interrupt or mask it as a generic error: guarantee urgent guidance!
            if deps.emergency_triggered and not isinstance(exc, SessionLockLostError):
                deps.stage = ConsultationStage.EMERGENCY_INTERRUPTED
                guidance = build_emergency_guidance_text(deps.emergency_reason)
                if not emergency_persisted_in_turn:
                    try:
                        await _persist_emergency_now(deps.emergency_reason)
                    except Exception:
                        pass
                yield format_sse("status", {"label": "检测到高风险线索，正在切换安全提示……"})
                yield format_sse("delta", {"text": guidance})
                yield format_sse(
                    "done",
                    {
                        "session_id": session_id,
                        "stage": ConsultationStage.EMERGENCY_INTERRUPTED,
                        "emergency_triggered": True,
                        "user_stopped": deps.user_stopped,
                        "artifact_id": None,
                        "convergence_decision": None,
                        "citations": deps.citations_collected,
                        "loaded_references": deps.loaded_references,
                    },
                )
            else:
                yield format_sse("error", sanitize_error_for_client(exc))
        finally:
            await self.release_turn_session(session_id, lock_token=lock_token)
