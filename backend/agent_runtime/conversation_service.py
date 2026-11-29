"""Core Pydantic AI conversation service managing 4-stage lifecycle, persistence, and SSE."""

from __future__ import annotations

import asyncio
import json
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, AsyncIterator, Iterator

from asgiref.sync import sync_to_async
from django.conf import settings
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
    extract_clean_dialogue_transcript,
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
from agent_runtime.schemas import ConsultationReport, ConvergenceAssessment
from agent_runtime.streaming import (
    SessionBusyError,
    format_sse,
    sanitize_error_for_client,
    tool_status_label,
)


STALE_LOCK_MINUTES = 5

# Optional test-only override registry allowing Django AsyncClient tests to inject FunctionModels
# cleanly without modifying environment variables or leaking between test cases.
_TEST_MODEL_BUNDLE_OVERRIDE: ModelBundle | None = None
_TEST_RETRIEVAL_OVERRIDE: KnowledgeRetrievalService | None = None

# In-process async guard per session_id for immediate contention detection under ASGI.
_IN_PROCESS_ACTIVE_SESSIONS: set[str] = set()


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


@sync_to_async(thread_sensitive=True)
def _acquire_session_lock(session_id: str, skill_name: str) -> ChatSession:
    """Create session if needed and atomically claim exclusive turn-processing lock."""
    session, _ = ChatSession.objects.get_or_create(
        session_id=session_id,
        defaults={"skill_name": skill_name, "stage": ConsultationStage.OPENING},
    )
    now = timezone.now()
    stale_cutoff = now - timedelta(minutes=STALE_LOCK_MINUTES)

    claimed = ChatSession.objects.filter(session_id=session_id).filter(
        Q(is_processing=False) | Q(processing_started_at__lt=stale_cutoff)
    ).update(is_processing=True, processing_started_at=now)

    if claimed == 0:
        raise SessionBusyError(f"Session {session_id!r} is currently processing another turn.")

    session.refresh_from_db()
    return session


@sync_to_async(thread_sensitive=True)
def _release_session_lock(session_id: str, claimed_at=None) -> None:
    qs = ChatSession.objects.filter(session_id=session_id)
    if claimed_at is not None:
        qs = qs.filter(processing_started_at=claimed_at)
    qs.update(
        is_processing=False,
        processing_started_at=None,
    )


@sync_to_async(thread_sensitive=True)
def _persist_session_state(
    session_id: str,
    *,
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
    ChatSession.objects.filter(session_id=session_id).update(**fields)


@sync_to_async(thread_sensitive=True)
def _save_consultation_artifact(
    session_id: str,
    *,
    assessment: ConvergenceAssessment,
    report: ConsultationReport,
) -> int:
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
def get_session_snapshot(session_id: str) -> dict[str, Any] | None:
    """Return a clean read-only snapshot of persisted session state and artifacts."""
    session = ChatSession.objects.filter(session_id=session_id).first()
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

    async def acquire_turn_session(self, session_id: str, skill_name: str) -> ChatSession:
        """Acquire both in-process and DB turn locks for session_id."""
        if session_id in _IN_PROCESS_ACTIVE_SESSIONS:
            raise SessionBusyError(f"Session {session_id!r} already has an active turn in progress.")
        _IN_PROCESS_ACTIVE_SESSIONS.add(session_id)
        try:
            return await _acquire_session_lock(session_id, skill_name)
        except Exception:
            _IN_PROCESS_ACTIVE_SESSIONS.discard(session_id)
            raise

    async def release_turn_session(self, session_id: str, claimed_at=None) -> None:
        try:
            await _release_session_lock(session_id, claimed_at=claimed_at)
        finally:
            _IN_PROCESS_ACTIVE_SESSIONS.discard(session_id)

    async def stream_turn(
        self,
        *,
        session: ChatSession,
        user_message: str,
        request_convergence: bool = False,
        generate_report: bool = False,
        stop_consultation: bool = False,
        force_report: bool = False,
    ) -> AsyncIterator[bytes]:
        """Execute one full SSE-streamed consultation turn with hard safety & 4-stage boundaries.

        Caller MUST have acquired `session` via `acquire_turn_session()` and this generator ALWAYS
        releases the session lock in its `finally` block (including on client disconnect).
        """
        session_id = session.session_id
        claimed_at = session.processing_started_at
        try:
            raw_history = deserialize_messages(session.messages_json)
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
                updated_history = _append_synthetic_turn(raw_history, user_message, guidance)
                await _persist_session_state(
                    session_id,
                    stage=deps.stage,
                    messages_json=serialize_messages(updated_history),
                    loaded_references=deps.loaded_references,
                    citations=deps.citations_collected,
                    emergency_triggered=True,
                    emergency_reason=reason,
                    user_stopped=deps.user_stopped,
                )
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
            # Check explicit user stop intent (without requesting a report)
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

            # ------------------------------------------------------------------
            # Stage 1 (Opening) / Stage 2 (Dynamic Inquiry) via run_stream_events()
            # Ensures full tool-call -> execution -> tool-return -> final generation loop.
            # ------------------------------------------------------------------
            consultation_agent = create_consultation_agent(bundle.consultation_model)
            async with consultation_agent.run_stream_events(
                user_message,
                deps=deps,
                message_history=raw_history,
                model_settings=bundle.model_settings,
            ) as events:
                async for event in events:
                    # Explicitly suppress ThinkingPart / ThinkingPartDelta from user output.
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
                        # Keep raw tool payloads internal to the Agent; never emit to SSE.
                        pass

                # Preserve FULL unpruned raw history in DB by appending only new_messages()
                # onto the original raw_history (ProcessHistory only compacts model context!).
                new_msgs = list(events.new_messages())

            updated_history = [*raw_history, *new_msgs]

            if deps.emergency_triggered:
                deps.stage = ConsultationStage.EMERGENCY_INTERRUPTED
            elif deps.user_stopped and not wants_convergence_or_report:
                deps.stage = ConsultationStage.STOPPED_BY_USER
            elif deps.stage == ConsultationStage.OPENING:
                deps.stage = ConsultationStage.DYNAMIC_INQUIRY

            await _persist_session_state(
                session_id,
                stage=deps.stage,
                messages_json=serialize_messages(updated_history),
                loaded_references=deps.loaded_references,
                citations=deps.citations_collected,
                emergency_triggered=deps.emergency_triggered,
                emergency_reason=deps.emergency_reason,
                user_stopped=deps.user_stopped or stop_check.is_stop_request,
            )

            # Hard Gate 2: Model-triggered emergency interrupt blocks Stage 3 & Stage 4.
            if deps.emergency_triggered:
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
            # Stage 3: Independent Convergence Assessment (diagnosis-method.md)
            # Triggered by user conclusion/report request or agent readiness signal.
            # ------------------------------------------------------------------
            should_run_convergence = bool(
                wants_convergence_or_report or deps.ready_for_convergence
            )
            artifact_id: int | None = None
            convergence_decision: str | None = None

            if should_run_convergence:
                yield format_sse("status", {"label": "正在进行专业收束判断……"})
                clean_transcript = extract_clean_dialogue_transcript(updated_history)
                user_forced_stop = bool(stop_check.is_stop_request or deps.user_stopped or force_report)

                convergence_prompt = (
                    "请依据以上收束判断规范，对本次完整问诊记录执行独立的阶段 3 收束判断。\n\n"
                    f"【是否用户主动要求提前结束/强制收束】：{'是（应按用户主动停止或有限收束保留缺口，不再强行退回追问）' if user_forced_stop else '否（若存在重要且可取得的关键信息缺口，请将 decision 设为 need_more_inquiry 并给出单一补充问句）'}\n\n"
                    f"【完整脱敏问诊对话记录】\n{clean_transcript}\n\n"
                    f"【前序已收集专业出处】：{'；'.join(deps.citations_collected) or '暂无'}\n"
                    "请综合正面证据、反向证据、缺失信息与专业知识依据输出严格校验的 ConvergenceAssessment。"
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
                    updated_history = _append_synthetic_turn(updated_history, "[系统安全复核]", guidance)
                    await _persist_session_state(
                        session_id,
                        stage=deps.stage,
                        messages_json=serialize_messages(updated_history),
                        loaded_references=deps.loaded_references,
                        citations=deps.citations_collected,
                        emergency_triggered=True,
                        emergency_reason=deps.emergency_reason,
                        user_stopped=deps.user_stopped,
                    )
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

                assessment: ConvergenceAssessment = conv_result.output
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

                # Persist Stage 3 convergence result BEFORE invoking Stage 4 Report Agent.
                deps.stage = ConsultationStage.CONVERGENCE
                await _persist_session_state(
                    session_id,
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
                # Stage 4: Independent Structured Report Generation (report-template.md)
                # Formats completed Stage 3 ConvergenceAssessment WITHOUT re-diagnosing.
                # ------------------------------------------------------------------
                should_generate_report = bool(
                    generate_report or stop_check.wants_report or not request_convergence
                )
                if should_generate_report and not deps.emergency_triggered:
                    yield format_sse("status", {"label": "正在整理问诊报告……"})
                    report_prompt = (
                        "请严格依据以下【完整脱敏问诊记录】与【已完成的阶段 3 收束判断结果】生成七模块 ConsultationReport。\n"
                        "严禁重新诊断、严禁编造未取得四诊信息、严禁改写不确定性。\n\n"
                        f"【完整脱敏问诊对话记录】\n{clean_transcript}\n\n"
                        "【已完成的阶段 3 收束判断（ConvergenceAssessment JSON）】\n"
                        f"{json.dumps(assessment.model_dump(), ensure_ascii=False, indent=2)}\n\n"
                        f"【本会话实际收集的专业出处】：{'；'.join(deps.citations_collected) or '无已查阅本地来源'}\n"
                    )
                    report_agent = create_report_agent(bundle.report_model)
                    report_result = await report_agent.run(
                        report_prompt,
                        deps=deps,
                        model_settings=bundle.model_settings,
                    )
                    report: ConsultationReport = report_result.output

                    # Enforce Stage 4 -> Stage 3 consistency: Report Agent formats Stage 3 results
                    # and must never upgrade Stage 3's convergence_mode or drop verified references.
                    updates: dict[str, Any] = {}
                    if report.convergence_mode != assessment.convergence_mode:
                        updates["convergence_mode"] = assessment.convergence_mode
                    if (
                        assessment.professional_references
                        and not report.syndrome_analysis.professional_references
                    ):
                        updates["syndrome_analysis"] = report.syndrome_analysis.model_copy(
                            update={"professional_references": list(assessment.professional_references)}
                        )
                    if updates:
                        report = report.model_copy(update=updates)

                    # Defense in depth: ensure no artifact is ever persisted if emergency flipped.
                    if not deps.emergency_triggered:
                        artifact_id = await _save_consultation_artifact(
                            session_id,
                            assessment=assessment,
                            report=report,
                        )
                        deps.stage = ConsultationStage.REPORT_GENERATED
                        await _persist_session_state(
                            session_id,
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
            # Client disconnected mid-stream; release lock cleanly in finally and re-raise.
            raise
        except Exception as exc:
            yield format_sse("error", sanitize_error_for_client(exc))
        finally:
            await self.release_turn_session(session_id, claimed_at=claimed_at)
