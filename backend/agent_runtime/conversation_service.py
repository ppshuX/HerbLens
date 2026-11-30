"""Core Main Graph Engine & Account-owned ChatRuntimeService for HerbLens PR #4A.

Responsibilities:
1. `MainGraphRunner`: Shared online conversational state machine supporting:
   - Default ordinary chat (`GeneralAgent`) with proactive Skill offer (`offer_tcm_consultation`)
   - Explicit intent trigger or user confirmation switching into `inquire-tree`
   - Full 4-stage TCM consultation (`ConsultationAgent` -> `ConvergenceAgent` -> `ReportAgent`)
   - Automatic return to ordinary chat after report generation, user stop, or emergency interrupt
   - Per-consultation emergency scope (terminates ONLY the active consultation, blocks its report,
     never bricks subsequent ordinary chat or future fresh consultations in the same `ChatSession`)
2. `ChatRuntimeService`: Account-owned persistent adapter enforcing `Account` data isolation,
   `lock_token` write fencing, immutable `ChatTurn` creation, and non-blocking `ObserverJob` enqueueing.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any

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

from accounts.models import Account, AccountPreference
from agent_runtime.agents import (
    create_consultation_agent,
    create_convergence_agent,
    create_general_agent,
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
from agent_runtime.models import (
    ChatContextItem,
    ChatSession,
    ChatTurn,
    ConsultationArtifact,
    ObserverJob,
)
from agent_runtime.retrieval_trace import new_trace_id, record_convergence
from agent_runtime.safety import (
    build_emergency_guidance_text,
    check_emergency_signals,
    check_explicit_skill_trigger,
    check_skill_offer_response,
    check_user_stop_intent,
)
from agent_runtime.schemas import (
    ConsultationReport,
    ConvergenceAssessment,
    ReportNarrativeFields,
    ground_convergence_assessment,
)
from agent_runtime.skill_loader import load_skill
from agent_runtime.streaming import (
    SessionBusyError,
    SessionLockLostError,
    SessionNotFoundError,
    format_sse,
    sanitize_error_for_client,
    tool_status_label,
)


STALE_LOCK_MINUTES = 5

# Test-only dependency override hooks for deterministic FunctionModel / AsyncClient tests.
_TEST_MODEL_BUNDLE_OVERRIDE: ModelBundle | None = None
_TEST_RETRIEVAL_OVERRIDE: KnowledgeRetrievalService | None = None

# In-process fencing tracker: session_id -> active lock_token.
_IN_PROCESS_ACTIVE_LOCKS: dict[str, str] = {}


@contextmanager
def override_runtime_dependencies(
    *,
    model_bundle: ModelBundle | None = None,
    retrieval_service: KnowledgeRetrievalService | None = None,
) -> Iterator[None]:
    """Context manager for injecting deterministic models/backends in Django tests."""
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


def resolve_active_model_bundle(explicit: ModelBundle | None = None) -> ModelBundle:
    if explicit is not None:
        return explicit
    if _TEST_MODEL_BUNDLE_OVERRIDE is not None:
        return _TEST_MODEL_BUNDLE_OVERRIDE
    return build_model_bundle()


def resolve_active_retrieval_service(
    explicit: KnowledgeRetrievalService | None = None,
) -> KnowledgeRetrievalService:
    if explicit is not None:
        return explicit
    if _TEST_RETRIEVAL_OVERRIDE is not None:
        return _TEST_RETRIEVAL_OVERRIDE
    return KnowledgeRetrievalService()


def _generate_server_session_id() -> str:
    return f"cs-{secrets.token_urlsafe(18)}"


def _generate_turn_id() -> str:
    return f"turn-{secrets.token_urlsafe(14)}"


def _generate_observer_job_id() -> str:
    return f"obs-{secrets.token_urlsafe(14)}"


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


@dataclass
class TurnExecutionState:
    """In-memory conversational working state shared by Persistent Mode and Temporary Mode."""

    session_id: str
    active_skill: str = ""
    pending_skill_offer: str = ""
    stage: str = ConsultationStage.IDLE
    consultation_seq: int = 0
    last_consultation_end_msg_idx: int = 0
    stopped_consultation_end_msg_idx: int = 0
    raw_history: list[ModelMessage] = field(default_factory=list)
    requires_local_model: bool = False
    loaded_references: list[str] = field(default_factory=list)
    precompacted_references: set[str] = field(default_factory=set)
    citations: list[str] = field(default_factory=list)
    convergence_json: dict[str, Any] | None = None
    last_emergency_reason: str = ""
    user_instructions: str = ""
    active_context_items: list[dict[str, str]] = field(default_factory=list)


CheckpointCallback = Callable[[TurnExecutionState, list[ModelMessage], str, bool], Awaitable[None]]
SaveArtifactCallback = Callable[
    [TurnExecutionState, list[ModelMessage], ConvergenceAssessment, ConsultationReport, str],
    Awaitable[int | None],
]
FinalizeTurnCallback = Callable[
    [TurnExecutionState, list[ModelMessage], str, str],
    Awaitable[dict[str, Any]],
]
CleanupCallback = Callable[[], Awaitable[None]]


class MainGraphRunner:
    """Executes one online Main Graph turn (General Chat <-> Skill Consultation) over SSE."""

    def __init__(
        self,
        *,
        model_bundle: ModelBundle | None = None,
        retrieval_service: KnowledgeRetrievalService | None = None,
        skills_dir: Path | None = None,
        trace: bool = False,
    ) -> None:
        self._explicit_model_bundle = model_bundle
        self._explicit_retrieval = retrieval_service
        self._skills_dir = Path(skills_dir or settings.SKILLS_DIR).resolve()
        # Only formal-mode turns record retrieval traces; temporary mode keeps its no-trace promise.
        self._trace = trace

    async def stream_turn(
        self,
        *,
        state: TurnExecutionState,
        user_message: str,
        start_skill: str = "",
        confirm_skill_offer: bool | None = None,
        request_convergence: bool = False,
        generate_report: bool = False,
        stop_consultation: bool = False,
        force_report: bool = False,
        on_checkpoint: CheckpointCallback | None = None,
        on_save_artifact: SaveArtifactCallback | None = None,
        on_finalize_turn: FinalizeTurnCallback | None = None,
        on_cleanup: CleanupCallback | None = None,
    ) -> AsyncIterator[bytes]:
        """Run one complete Main Graph turn and emit user-safe SSE events (`status`, `delta`, `report`, `done`)."""
        session_id = state.session_id
        updated_history: list[ModelMessage] = list(state.raw_history)
        assistant_chunks: list[str] = []
        emergency_persisted_in_turn = False
        emergency_guidance_emitted = False

        deps = HerbLensDeps(
            session_id=session_id,
            skills_dir=self._skills_dir,
            retrieval_service=resolve_active_retrieval_service(self._explicit_retrieval),
            active_skill=state.active_skill,
            pending_skill_offer=state.pending_skill_offer,
            stage=state.stage,
            user_instructions=state.user_instructions,
            active_context_items=list(state.active_context_items),
            loaded_references=list(state.loaded_references),
            compacted_references=set(state.precompacted_references),
            citations_collected=list(state.citations),
        )
        deps.trace_id = new_trace_id() if self._trace else ""

        async def _persist_emergency_now(reason: str) -> None:
            nonlocal emergency_persisted_in_turn, updated_history
            was_in_consultation = bool(state.active_skill or deps.active_skill)
            guidance = build_emergency_guidance_text(reason)
            em_history = _append_synthetic_turn(state.raw_history, user_message, guidance)
            state.active_skill = ""
            state.pending_skill_offer = ""
            state.stage = ConsultationStage.EMERGENCY_INTERRUPTED
            state.last_emergency_reason = reason
            state.loaded_references = list(deps.loaded_references)
            state.citations = list(deps.citations_collected)
            if was_in_consultation:
                state.stopped_consultation_end_msg_idx = 0
                state.last_consultation_end_msg_idx = len(em_history)
            updated_history = em_history
            if on_checkpoint is not None:
                await on_checkpoint(state, em_history, guidance, True)
            emergency_persisted_in_turn = True

        def bind_local_model() -> None:
            state.requires_local_model = True

        deps.on_local_fulltext_read = bind_local_model
        deps.on_emergency_persist = _persist_emergency_now

        async def _build_done_payload(
            *,
            turn_mode: str,
            emergency_triggered: bool,
            user_stopped: bool,
            artifact_id: int | None = None,
            convergence_decision: str | None = None,
        ) -> dict[str, Any]:
            assistant_text = "".join(assistant_chunks).strip()
            extra: dict[str, Any] = {}
            if on_finalize_turn is not None:
                extra = await on_finalize_turn(state, updated_history, assistant_text, turn_mode)
            payload: dict[str, Any] = {
                "session_id": session_id,
                "mode": turn_mode,
                "active_skill": state.active_skill,
                "pending_skill_offer": state.pending_skill_offer,
                "stage": state.stage,
                "consultation_seq": state.consultation_seq,
                "emergency_triggered": emergency_triggered,
                "user_stopped": user_stopped,
                "artifact_id": artifact_id,
                "convergence_decision": convergence_decision,
                "citations": list(state.citations),
                "loaded_references": list(state.loaded_references),
            }
            payload.update(extra)
            return payload

        try:
            # ------------------------------------------------------------------
            # Hard Gate 1: Independent pre-model server-side emergency screening.
            # Scoped strictly to THIS turn / active consultation (never bricks session).
            # ------------------------------------------------------------------
            safety_check = check_emergency_signals(user_message)
            if safety_check.is_emergency:
                reason = safety_check.reason
                deps.emergency_triggered = True
                deps.emergency_reason = reason
                guidance = build_emergency_guidance_text(reason)
                await _persist_emergency_now(reason)
                assistant_chunks.append(guidance)
                emergency_guidance_emitted = True
                yield format_sse("status", {"label": "检测到高风险线索，正在切换安全提示……"})
                yield format_sse("delta", {"text": guidance})
                done_payload = await _build_done_payload(
                    turn_mode="emergency_interrupt",
                    emergency_triggered=True,
                    user_stopped=False,
                )
                yield format_sse("done", done_payload)
                return

            stop_check = check_user_stop_intent(
                user_message,
                explicit_stop=stop_consultation,
                explicit_generate_report=generate_report,
            )
            wants_convergence_or_report = bool(
                not stop_check.refuses_report and (request_convergence or stop_check.wants_report)
            )

            # ------------------------------------------------------------------
            # Routing when NO Skill is currently active (`state.active_skill == ""`)
            # ------------------------------------------------------------------
            triggered_skill = ""
            if not state.active_skill:
                triggered_skill = check_explicit_skill_trigger(
                    user_message,
                    explicit_start_skill=start_skill,
                )
                offer_decision = "unrelated"
                if not triggered_skill and state.pending_skill_offer:
                    offer_decision = check_skill_offer_response(
                        user_message,
                        confirm_skill_offer=confirm_skill_offer,
                    )
                    if offer_decision == "accepted":
                        triggered_skill = state.pending_skill_offer

                # Hard block: never generate a consultation report for a previously
                # emergency-interrupted consultation.
                if (
                    not triggered_skill
                    and state.stage == ConsultationStage.EMERGENCY_INTERRUPTED
                    and wants_convergence_or_report
                ):
                    refusal = (
                        "上一次问诊因检测到疑似急危重风险线索已安全终止，按医疗安全规范不会生成该次常规中医问诊报告。"
                        "若线下急诊风险已妥善排除，您可以继续普通对话或重新开启一次新的问诊。"
                    )
                    updated_history = _append_synthetic_turn(state.raw_history, user_message, refusal)
                    assistant_chunks.append(refusal)
                    if on_checkpoint is not None:
                        await on_checkpoint(state, updated_history, refusal, False)
                    yield format_sse("delta", {"text": refusal})
                    done_payload = await _build_done_payload(
                        turn_mode="general_chat",
                        emergency_triggered=False,
                        user_stopped=False,
                    )
                    yield format_sse("done", done_payload)
                    return

                # Allow generating a `用户主动停止` report for a previously user-stopped consultation
                # even if the user had ordinary chat turns in between!
                has_unreported_stopped = (
                    state.consultation_seq > 0
                    and state.stopped_consultation_end_msg_idx > state.last_consultation_end_msg_idx
                )
                if (
                    not triggered_skill
                    and (state.stage == ConsultationStage.STOPPED_BY_USER or has_unreported_stopped)
                    and state.consultation_seq > 0
                    and wants_convergence_or_report
                ):
                    state.active_skill = "inquire-tree"
                    state.stage = ConsultationStage.STOPPED_BY_USER
                    deps.active_skill = "inquire-tree"
                    deps.stage = ConsultationStage.STOPPED_BY_USER
                    deps.user_stopped = True
                elif triggered_skill:
                    await sync_to_async(load_skill, thread_sensitive=True)(
                        triggered_skill,
                        skills_dir=self._skills_dir,
                    )
                    from_pending_offer = bool(
                        state.pending_skill_offer and offer_decision == "accepted"
                    )
                    if not from_pending_offer or has_unreported_stopped:
                        # Explicit fresh trigger (or replacing an unreported stopped consultation)
                        # starts the new transcript window cleanly.
                        if not from_pending_offer:
                            state.last_consultation_end_msg_idx = len(state.raw_history)
                        elif state.stopped_consultation_end_msg_idx > 0:
                            state.last_consultation_end_msg_idx = state.stopped_consultation_end_msg_idx
                    state.stopped_consultation_end_msg_idx = 0
                    state.consultation_seq += 1
                    state.active_skill = triggered_skill
                    state.pending_skill_offer = ""
                    state.stage = ConsultationStage.OPENING
                    state.loaded_references = []
                    state.citations = []
                    state.convergence_json = None
                    state.last_emergency_reason = ""

                    deps.active_skill = state.active_skill
                    deps.pending_skill_offer = ""
                    deps.stage = state.stage
                    deps.loaded_references = []
                    deps.compacted_references = set()
                    deps.citations_collected = []
                else:
                    # Clear stale pending offer if declined or ignored on a normal chat turn.
                    if state.pending_skill_offer and offer_decision in {"declined", "unrelated"}:
                        state.pending_skill_offer = ""

            # User explicitly stops routine consultation WITHOUT asking for a report ->
            # exit `active_skill` cleanly so subsequent casual chat goes to `GeneralAgent`.
            if state.active_skill and stop_check.is_stop_request and not wants_convergence_or_report:
                deps.user_stopped = True
                deps.user_stop_reason = stop_check.reason
                state.active_skill = ""
                state.pending_skill_offer = ""
                state.stage = ConsultationStage.STOPPED_BY_USER
                stop_reply = (
                    "好的，已按您的要求立即停止本次中医问诊，我们已回到普通对话。"
                    "如需基于目前已收集的信息整理阶段性问诊报告，或继续其他话题，请随时告诉我。"
                )
                updated_history = _append_synthetic_turn(state.raw_history, user_message, stop_reply)
                state.stopped_consultation_end_msg_idx = len(updated_history)
                assistant_chunks.append(stop_reply)
                if on_checkpoint is not None:
                    await on_checkpoint(state, updated_history, stop_reply, False)
                yield format_sse("delta", {"text": stop_reply})
                done_payload = await _build_done_payload(
                    turn_mode="skill_consultation",
                    emergency_triggered=False,
                    user_stopped=True,
                )
                yield format_sse("done", done_payload)
                return

            bundle = resolve_active_model_bundle(self._explicit_model_bundle)
            if state.requires_local_model and bundle.is_remote_model:
                yield format_sse("error", {
                    "code": "local_model_required",
                    "message": "本会话的资料仅限本地模型使用，请切回本地模型或新建会话。",
                })
                return
            deps.allow_authorized_local_fulltext = not bundle.is_remote_model

            # ------------------------------------------------------------------
            # Branch A: Ordinary Chat (`GeneralAgent`) when `state.active_skill == ""`
            # ------------------------------------------------------------------
            if not state.active_skill:
                deps.stage = ConsultationStage.IDLE
                deps.trace_phase = "general"
                general_agent = create_general_agent(bundle.effective_general_model)
                emergency_short_circuited = False
                new_msgs: list[ModelMessage] = []

                async with general_agent.run_stream_events(
                    user_message,
                    deps=deps,
                    message_history=state.raw_history,
                    model_settings=bundle.model_settings,
                ) as events:
                    async for event in events:
                        if isinstance(event, PartStartEvent):
                            if isinstance(event.part, ThinkingPart):
                                continue
                            if isinstance(event.part, TextPart) and event.part.content:
                                assistant_chunks.append(event.part.content)
                                yield format_sse("delta", {"text": event.part.content})
                        elif isinstance(event, PartDeltaEvent):
                            if isinstance(event.delta, ThinkingPartDelta):
                                continue
                            if isinstance(event.delta, TextPartDelta) and event.delta.content_delta:
                                assistant_chunks.append(event.delta.content_delta)
                                yield format_sse("delta", {"text": event.delta.content_delta})
                        elif isinstance(event, FunctionToolCallEvent):
                            yield format_sse("status", {"label": tool_status_label(event.part.tool_name)})
                        elif isinstance(event, FunctionToolResultEvent):
                            if deps.emergency_triggered:
                                emergency_short_circuited = True
                                break

                    if not emergency_short_circuited:
                        new_msgs = list(events.new_messages())

                if emergency_short_circuited or deps.emergency_triggered:
                    guidance = build_emergency_guidance_text(deps.emergency_reason)
                    if not emergency_persisted_in_turn:
                        await _persist_emergency_now(deps.emergency_reason)
                    assistant_chunks.append(guidance)
                    emergency_guidance_emitted = True
                    yield format_sse("delta", {"text": guidance})
                    done_payload = await _build_done_payload(
                        turn_mode="emergency_interrupt",
                        emergency_triggered=True,
                        user_stopped=False,
                    )
                    yield format_sse("done", done_payload)
                    return

                updated_history = [*state.raw_history, *new_msgs]
                has_unreported_stopped = (
                    state.consultation_seq > 0
                    and state.stopped_consultation_end_msg_idx > state.last_consultation_end_msg_idx
                )
                state.stage = (
                    ConsultationStage.STOPPED_BY_USER
                    if has_unreported_stopped
                    else ConsultationStage.IDLE
                )
                state.pending_skill_offer = deps.offered_skill_this_turn or ""
                if not has_unreported_stopped:
                    state.citations = list(deps.citations_collected)
                    state.loaded_references = list(deps.loaded_references)

                assistant_text = "".join(assistant_chunks).strip()
                if on_checkpoint is not None:
                    await on_checkpoint(state, updated_history, assistant_text, False)

                done_payload = await _build_done_payload(
                    turn_mode="general_chat",
                    emergency_triggered=False,
                    user_stopped=False,
                )
                yield format_sse("done", done_payload)
                return

            # ------------------------------------------------------------------
            # Branch B: Active Skill Consultation (`state.active_skill == "inquire-tree"`)
            # ------------------------------------------------------------------
            deps.report_declined = stop_check.refuses_report
            deps.concluding_this_turn = wants_convergence_or_report

            skip_inquiry_for_stopped_report = (
                state.stage == ConsultationStage.STOPPED_BY_USER and wants_convergence_or_report
            )

            deps.consultation_seq = state.consultation_seq
            if not skip_inquiry_for_stopped_report:
                deps.trace_phase = "inquiry"
                consultation_agent = create_consultation_agent(bundle.consultation_model)
                emergency_short_circuited = False
                new_msgs = []

                async with consultation_agent.run_stream_events(
                    user_message,
                    deps=deps,
                    message_history=state.raw_history,
                    model_settings=bundle.model_settings,
                ) as events:
                    async for event in events:
                        if isinstance(event, PartStartEvent):
                            if isinstance(event.part, ThinkingPart):
                                continue
                            if isinstance(event.part, TextPart) and event.part.content:
                                assistant_chunks.append(event.part.content)
                                yield format_sse("delta", {"text": event.part.content})
                        elif isinstance(event, PartDeltaEvent):
                            if isinstance(event.delta, ThinkingPartDelta):
                                continue
                            if isinstance(event.delta, TextPartDelta) and event.delta.content_delta:
                                assistant_chunks.append(event.delta.content_delta)
                                yield format_sse("delta", {"text": event.delta.content_delta})
                        elif isinstance(event, FunctionToolCallEvent):
                            yield format_sse("status", {"label": tool_status_label(event.part.tool_name)})
                        elif isinstance(event, FunctionToolResultEvent):
                            if deps.emergency_triggered:
                                emergency_short_circuited = True
                                break

                    if not emergency_short_circuited:
                        new_msgs = list(events.new_messages())

                if emergency_short_circuited or deps.emergency_triggered:
                    guidance = build_emergency_guidance_text(deps.emergency_reason)
                    if not emergency_persisted_in_turn:
                        await _persist_emergency_now(deps.emergency_reason)
                    assistant_chunks.append(guidance)
                    emergency_guidance_emitted = True
                    yield format_sse("delta", {"text": guidance})
                    done_payload = await _build_done_payload(
                        turn_mode="emergency_interrupt",
                        emergency_triggered=True,
                        user_stopped=deps.user_stopped,
                    )
                    yield format_sse("done", done_payload)
                    return

                updated_history = [*state.raw_history, *new_msgs]
                state.loaded_references = list(deps.loaded_references)
                state.citations = list(deps.citations_collected)

                if deps.user_stopped and not wants_convergence_or_report:
                    state.active_skill = ""
                    state.pending_skill_offer = ""
                    state.stage = ConsultationStage.STOPPED_BY_USER
                    state.stopped_consultation_end_msg_idx = len(updated_history)
                elif state.stage == ConsultationStage.OPENING:
                    state.stage = ConsultationStage.DYNAMIC_INQUIRY
                    deps.stage = state.stage

                if on_checkpoint is not None:
                    await on_checkpoint(
                        state,
                        updated_history,
                        "".join(assistant_chunks).strip(),
                        False,
                    )
            else:
                # Append user's explicit report request on top of the stopped consultation history.
                report_ack = "正在基于此前已采集的问诊信息为您整理阶段性问诊报告。"
                updated_history = _append_synthetic_turn(state.raw_history, user_message, report_ack)
                assistant_chunks.append(report_ack)
                yield format_sse("delta", {"text": report_ack})

            # ------------------------------------------------------------------
            # Stage 3: Independent Convergence Assessment (`diagnosis-method.md`)
            # ------------------------------------------------------------------
            should_run_convergence = not stop_check.refuses_report and (
                wants_convergence_or_report or deps.ready_for_convergence
            )
            artifact_id: int | None = None
            convergence_decision: str | None = None

            if should_run_convergence:
                yield format_sse("status", {"label": "正在进行专业收束判断……"})
                slice_end = (
                    state.stopped_consultation_end_msg_idx
                    if state.stopped_consultation_end_msg_idx > state.last_consultation_end_msg_idx
                    else len(updated_history)
                )
                consultation_slice = (
                    updated_history[state.last_consultation_end_msg_idx : slice_end]
                    if state.last_consultation_end_msg_idx < slice_end
                    else updated_history
                )
                if skip_inquiry_for_stopped_report and slice_end < len(updated_history):
                    # Include corrections in the report request, excluding intervening general chat.
                    consultation_slice = [*consultation_slice, ModelRequest(parts=[UserPromptPart(content=user_message)])]
                dialogue_transcript = extract_dialogue_transcript(consultation_slice)
                user_forced_stop = bool(stop_check.is_stop_request or deps.user_stopped or force_report)

                convergence_prompt = (
                    "请依据以上收束判断规范，对当次问诊记录执行独立的阶段 3 收束判断。\n\n"
                    f"【是否用户主动要求提前结束/强制收束】：{'是（应按用户主动停止或有限收束保留缺口，不再强行退回追问）' if user_forced_stop else '否（若存在重要且可取得的关键信息缺口，请将 decision 设为 need_more_inquiry 并给出单一补充问句）'}\n\n"
                    f"【当次问诊纯对话记录（已剔除内部工具载荷与思考过程）】\n{dialogue_transcript}\n\n"
                    f"【当次问诊检索命中的候选出处】：{'；'.join(deps.citations_collected) or '无（未查阅到本地已核验专业出处，professional_references 必须为 []）'}\n"
                    "请综合正面证据、反向证据、缺失信息与实际查阅到的专业知识依据输出严格校验的 ConvergenceAssessment。"
                )

                deps.trace_phase = "convergence"
                citations_before_stage3 = list(deps.citations_collected)
                stage3_started = time.perf_counter()
                convergence_agent = create_convergence_agent(bundle.convergence_model)
                conv_result = await convergence_agent.run(
                    convergence_prompt,
                    deps=deps,
                    model_settings=bundle.model_settings,
                )
                stage3_latency_ms = (time.perf_counter() - stage3_started) * 1000

                # Hard Gate 3: Re-verify emergency state after Stage 3 review.
                if deps.emergency_triggered:
                    guidance = build_emergency_guidance_text(deps.emergency_reason)
                    if not emergency_persisted_in_turn:
                        await _persist_emergency_now(deps.emergency_reason)
                    assistant_chunks.append("\n\n" + guidance)
                    emergency_guidance_emitted = True
                    yield format_sse("status", {"label": "检测到高风险线索，正在切换安全提示……"})
                    yield format_sse("delta", {"text": "\n\n" + guidance})
                    done_payload = await _build_done_payload(
                        turn_mode="emergency_interrupt",
                        emergency_triggered=True,
                        user_stopped=deps.user_stopped,
                    )
                    yield format_sse("done", done_payload)
                    return

                state.citations = list(deps.citations_collected)
                assessment: ConvergenceAssessment = ground_convergence_assessment(
                    conv_result.output,
                    deps.citations_collected,
                )
                if (stop_check.is_stop_request or deps.user_stopped) and assessment.convergence_mode == "正常收束":
                    assessment = assessment.model_copy(update={"convergence_mode": "用户主动停止"})
                record_convergence(
                    deps,
                    raw=conv_result.output,
                    grounded=assessment,
                    citations_before=citations_before_stage3,
                    citations_after=list(deps.citations_collected),
                    latency_ms=stage3_latency_ms,
                )

                convergence_decision = assessment.decision
                state.convergence_json = assessment.model_dump()

                # Stage 3 -> Stage 2 Return Loop per diagnosis-method.md §5
                if assessment.decision == "need_more_inquiry" and not user_forced_stop:
                    state.stage = ConsultationStage.DYNAMIC_INQUIRY
                    follow_up = assessment.suggested_follow_up_question.strip()
                    if follow_up:
                        updated_history = [
                            *updated_history,
                            ModelResponse(parts=[TextPart(content=follow_up)]),
                        ]
                        assistant_chunks.append("\n\n" + follow_up)
                    if on_checkpoint is not None:
                        await on_checkpoint(
                            state,
                            updated_history,
                            "".join(assistant_chunks).strip(),
                            False,
                        )
                    if follow_up:
                        yield format_sse("delta", {"text": "\n\n" + follow_up})
                    done_payload = await _build_done_payload(
                        turn_mode="skill_consultation",
                        emergency_triggered=False,
                        user_stopped=deps.user_stopped,
                        convergence_decision=convergence_decision,
                    )
                    yield format_sse("done", done_payload)
                    return

                should_generate_report = bool(
                    generate_report or stop_check.wants_report or not request_convergence
                )
                state.stage = (
                    ConsultationStage.CONVERGENCE
                    if should_generate_report
                    else ConsultationStage.DYNAMIC_INQUIRY
                )
                if on_checkpoint is not None:
                    await on_checkpoint(
                        state,
                        updated_history,
                        "".join(assistant_chunks).strip(),
                        False,
                    )

                # ------------------------------------------------------------------
                # Stage 4: Structured Report Narrative (`report-template.md`)
                # Upon completion, `active_skill` resets to `""` so the session
                # seamlessly returns to ordinary chat and supports future consultations!
                # ------------------------------------------------------------------
                if should_generate_report and not deps.emergency_triggered:
                    yield format_sse("status", {"label": "正在整理问诊报告……"})
                    report_prompt = (
                        "请严格依据以下【当次问诊纯对话记录】整理面向用户的事实记录栏目（ReportNarrativeFields：一～五及安全提示）。\n"
                        "第六、七模块（问诊小结、收束情况、证候倾向、专业依据与判断局限）将由服务端直接复用下方已校验的阶段 3 结果，你不需要也不得重新诊断。\n\n"
                        f"【当次问诊纯对话记录（已剔除内部工具载荷与思考过程）】\n{dialogue_transcript}\n\n"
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

                    # Exit active consultation cleanly -> session returns to ordinary chat!
                    state.active_skill = ""
                    state.pending_skill_offer = ""
                    state.stage = ConsultationStage.REPORT_GENERATED
                    state.stopped_consultation_end_msg_idx = 0
                    state.last_consultation_end_msg_idx = len(updated_history)

                    if not "".join(assistant_chunks).strip():
                        summary_line = "已为您整理生成本次中医问诊结构化报告。"
                        assistant_chunks.append(summary_line)
                        yield format_sse("delta", {"text": summary_line})

                    if on_save_artifact is not None:
                        artifact_id = await on_save_artifact(
                            state,
                            updated_history,
                            assessment,
                            report,
                            "".join(assistant_chunks).strip(),
                        )

                    yield format_sse(
                        "report",
                        {
                            "artifact_id": artifact_id,
                            "consultation_seq": state.consultation_seq,
                            "convergence_assessment": assessment.model_dump(),
                            "report": report.model_dump(),
                            "report_markdown": report.to_markdown(),
                        },
                    )

            done_payload = await _build_done_payload(
                turn_mode="skill_consultation",
                emergency_triggered=False,
                user_stopped=bool(deps.user_stopped or stop_check.is_stop_request),
                artifact_id=artifact_id,
                convergence_decision=convergence_decision,
            )
            yield format_sse("done", done_payload)

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            # Never lose an emergency interrupt even if a subsequent model call failed!
            if emergency_persisted_in_turn or deps.emergency_triggered:
                guidance = build_emergency_guidance_text(
                    deps.emergency_reason or state.last_emergency_reason
                )
                if not emergency_persisted_in_turn:
                    try:
                        await _persist_emergency_now(
                            deps.emergency_reason or "检测到疑似急危重风险线索"
                        )
                    except Exception:
                        pass
                if not emergency_guidance_emitted:
                    assistant_chunks.append(guidance)
                    yield format_sse("delta", {"text": guidance})
                done_payload = await _build_done_payload(
                    turn_mode="emergency_interrupt",
                    emergency_triggered=True,
                    user_stopped=deps.user_stopped,
                )
                yield format_sse("done", done_payload)
                return
            yield format_sse("error", sanitize_error_for_client(exc))
        finally:
            if on_cleanup is not None:
                await on_cleanup()


# ==============================================================================
# Persistent Formal Account Mode (`ChatRuntimeService` + Account Queries)
# ==============================================================================


@sync_to_async(thread_sensitive=True)
def create_account_session(
    *,
    account: Account,
    title: str = "",
    active_skill: str = "",
) -> ChatSession:
    """Create a new server-issued ChatSession strictly owned by `account`."""
    if account is None or not account.pk:
        raise ValueError("Authenticated Account is required to create a persistent session.")
    clean_skill = (active_skill or "").strip()
    initial_stage = ConsultationStage.OPENING if clean_skill else ConsultationStage.IDLE
    initial_seq = 1 if clean_skill else 0
    return ChatSession.objects.create(
        session_id=_generate_server_session_id(),
        account=account,
        title=(title or "").strip()[:160],
        active_skill=clean_skill,
        stage=initial_stage,
        active_consultation_seq=initial_seq,
    )


@sync_to_async(thread_sensitive=True)
def list_account_sessions(*, account: Account) -> list[dict[str, Any]]:
    """Return summary rows ONLY for sessions owned by `account`."""
    qs = ChatSession.objects.filter(account=account).order_by("-updated_at", "-id")
    return [
        {
            "session_id": s.session_id,
            "title": s.title,
            "active_skill": s.active_skill,
            "pending_skill_offer": s.pending_skill_offer,
            "stage": s.stage,
            "active_consultation_seq": s.active_consultation_seq,
            "turn_count": s.turn_count,
            "last_observed_turn_seq": s.last_observed_turn_seq,
            "updated_at": s.updated_at.isoformat(),
            "created_at": s.created_at.isoformat(),
        }
        for s in qs
    ]


@sync_to_async(thread_sensitive=True)
def get_account_session_snapshot(session_id: str, *, account: Account) -> dict[str, Any] | None:
    """Return full session snapshot ONLY when `session_id` belongs to `account`."""
    session = ChatSession.objects.filter(session_id=session_id, account=account).first()
    if session is None:
        return None
    messages = deserialize_messages(session.messages_json)
    turns = [
        {
            "turn_id": t.turn_id,
            "seq": t.seq,
            "mode": t.mode,
            "consultation_seq": t.consultation_seq,
            "user_text": t.user_text,
            "attachments_meta": list(t.attachments_meta_json or []),
            "assistant_text": t.assistant_text,
            "created_at": t.created_at.isoformat(),
        }
        for t in session.turns.order_by("seq")
    ]
    artifacts = [
        {
            "id": art.pk,
            "consultation_seq": art.consultation_seq,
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
        "account_id": str(session.account_id),
        "title": session.title,
        "active_skill": session.active_skill,
        "pending_skill_offer": session.pending_skill_offer,
        "stage": session.stage,
        "active_consultation_seq": session.active_consultation_seq,
        "turn_count": session.turn_count,
        "last_observed_turn_seq": session.last_observed_turn_seq,
        "version": session.version,
        "message_count": len(messages),
        "loaded_references": list(session.loaded_references or []),
        "citations": list(session.citations or []),
        "last_emergency_reason": session.last_emergency_reason,
        "convergence_assessment": session.convergence_json,
        "turns": turns,
        "artifacts": artifacts,
    }


@sync_to_async(thread_sensitive=True)
def get_account_session_context(session_id: str, *, account: Account) -> dict[str, Any] | None:
    """Return atomic ChatContextItems + provenance links ONLY for the owning `account`."""
    session = ChatSession.objects.filter(session_id=session_id, account=account).first()
    if session is None:
        return None
    items_qs = (
        session.context_items.select_related("superseded_by")
        .prefetch_related("source_links__turn")
        .order_by("id")
    )
    items = [
        {
            "item_id": item.item_id,
            "item_type": item.item_type,
            "content": item.content,
            "status": item.status,
            "superseded_by_item_id": item.superseded_by.item_id if item.superseded_by else None,
            "source_turn_ids": [link.turn.turn_id for link in item.source_links.all()],
            "updated_at": item.updated_at.isoformat(),
        }
        for item in items_qs
    ]
    jobs = [
        {
            "job_id": j.job_id,
            "turn_seq": j.turn_seq,
            "status": j.status,
            "attempts": j.attempts,
        }
        for j in session.observer_jobs.order_by("turn_seq")
    ]
    return {
        "session_id": session.session_id,
        "last_observed_turn_seq": session.last_observed_turn_seq,
        "active_items": [i for i in items if i["status"] == ChatContextItem.Status.ACTIVE],
        "all_items": items,
        "observer_jobs": jobs,
    }


@sync_to_async(thread_sensitive=True)
def get_or_update_account_preferences(
    *,
    account: Account,
    user_instructions: str | None = None,
) -> dict[str, Any]:
    """Read or update Account-scoped L2 `user_instructions` (`AccountPreference`)."""
    pref, _ = AccountPreference.objects.get_or_create(account=account)
    if user_instructions is not None:
        pref.user_instructions = user_instructions.strip()
        pref.save(update_fields=["user_instructions", "updated_at"])
    return {
        "account_id": str(account.account_id),
        "user_instructions": pref.user_instructions,
        "updated_at": pref.updated_at.isoformat(),
    }


@sync_to_async(thread_sensitive=True)
def _acquire_account_session_lock(
    *,
    account: Account,
    session_id: str | None,
    initial_skill: str = "",
) -> tuple[ChatSession, str, str, list[dict[str, str]]]:
    """Claim exclusive fenced lock on an Account-owned session and load L2/L3 context inputs."""
    now = timezone.now()
    stale_cutoff = now - timedelta(minutes=STALE_LOCK_MINUTES)
    lock_token = secrets.token_hex(16)

    if not session_id:
        clean_skill = (initial_skill or "").strip()
        session = ChatSession.objects.create(
            session_id=_generate_server_session_id(),
            account=account,
            active_skill=clean_skill,
            stage=ConsultationStage.OPENING if clean_skill else ConsultationStage.IDLE,
            active_consultation_seq=1 if clean_skill else 0,
            is_processing=True,
            processing_started_at=now,
            lock_token=lock_token,
        )
    else:
        exists = ChatSession.objects.filter(session_id=session_id, account=account).exists()
        if not exists:
            raise SessionNotFoundError(f"Session {session_id!r} not found for account.")

        claimed = (
            ChatSession.objects.filter(session_id=session_id, account=account)
            .filter(Q(is_processing=False) | Q(processing_started_at__lt=stale_cutoff))
            .update(
                is_processing=True,
                processing_started_at=now,
                lock_token=lock_token,
            )
        )
        if claimed == 0:
            raise SessionBusyError(f"Session {session_id!r} is currently processing another turn.")

        session = ChatSession.objects.get(session_id=session_id, account=account)

    pref = AccountPreference.objects.filter(account=account).first()
    user_instructions = pref.user_instructions if pref is not None else ""
    active_items = [
        {"item_id": item.item_id, "item_type": item.item_type, "content": item.content}
        for item in session.context_items.filter(status=ChatContextItem.Status.ACTIVE).order_by("id")
    ]
    return session, lock_token, user_instructions, active_items


@sync_to_async(thread_sensitive=True)
def _release_account_session_lock(session_id: str, *, lock_token: str) -> None:
    if not lock_token:
        return
    ChatSession.objects.filter(session_id=session_id, lock_token=lock_token).update(
        is_processing=False,
        processing_started_at=None,
        lock_token="",
    )


@sync_to_async(thread_sensitive=True)
def _persist_fenced_checkpoint(
    *,
    session_id: str,
    account: Account,
    lock_token: str,
    state: TurnExecutionState,
    messages_json: str,
) -> None:
    updated = ChatSession.objects.filter(
        session_id=session_id,
        account=account,
        lock_token=lock_token,
    ).update(
        active_skill=state.active_skill,
        pending_skill_offer=state.pending_skill_offer,
        stage=state.stage,
        active_consultation_seq=state.consultation_seq,
        last_consultation_end_msg_idx=state.last_consultation_end_msg_idx,
        stopped_consultation_end_msg_idx=state.stopped_consultation_end_msg_idx,
        requires_local_model=state.requires_local_model,
        messages_json=messages_json,
        loaded_references=state.loaded_references,
        citations=state.citations,
        convergence_json=state.convergence_json,
        last_emergency_reason=state.last_emergency_reason,
        version=F("version") + 1,
        updated_at=timezone.now(),
    )
    if updated == 0:
        raise SessionLockLostError(f"Lock token lost before checkpointing session {session_id!r}.")


@sync_to_async(thread_sensitive=True)
def _save_fenced_consultation_artifact(
    *,
    session_id: str,
    account: Account,
    lock_token: str,
    state: TurnExecutionState,
    messages_json: str,
    assessment: ConvergenceAssessment,
    report: ConsultationReport,
) -> int:
    with transaction.atomic():
        updated = ChatSession.objects.filter(
            session_id=session_id,
            account=account,
            lock_token=lock_token,
        ).update(
            active_skill=state.active_skill,
            pending_skill_offer=state.pending_skill_offer,
            stage=state.stage,
            active_consultation_seq=state.consultation_seq,
            last_consultation_end_msg_idx=state.last_consultation_end_msg_idx,
            stopped_consultation_end_msg_idx=state.stopped_consultation_end_msg_idx,
            requires_local_model=state.requires_local_model,
            messages_json=messages_json,
            loaded_references=state.loaded_references,
            citations=state.citations,
            convergence_json=assessment.model_dump(),
            last_emergency_reason=state.last_emergency_reason,
            version=F("version") + 1,
            updated_at=timezone.now(),
        )
        if updated == 0:
            raise SessionLockLostError(f"Lock token lost before saving artifact for {session_id!r}.")
        session = ChatSession.objects.get(session_id=session_id, account=account)
        artifact = ConsultationArtifact.objects.create(
            session=session,
            account=account,
            consultation_seq=max(1, state.consultation_seq),
            convergence_mode=report.convergence_mode,
            convergence_json=assessment.model_dump(),
            report_json=report.model_dump(),
            report_markdown=report.to_markdown(),
        )
        return int(artifact.pk)


@sync_to_async(thread_sensitive=True)
def _commit_fenced_turn_and_enqueue_observer(
    *,
    session_id: str,
    account: Account,
    lock_token: str,
    state: TurnExecutionState,
    messages_json: str,
    user_message: str,
    attachments_meta: list[dict[str, Any]],
    assistant_text: str,
    turn_mode: str,
    artifact_pair: tuple[ConvergenceAssessment, ConsultationReport] | None = None,
) -> dict[str, Any]:
    """Atomically commit ChatSession (+ optional ConsultationArtifact) + ChatTurn + ObserverJob."""
    with transaction.atomic():
        session = (
            ChatSession.objects.select_for_update()
            .filter(session_id=session_id, account=account, lock_token=lock_token)
            .first()
        )
        if session is None:
            raise SessionLockLostError(f"Lock token lost before committing turn for {session_id!r}.")

        next_seq = session.turn_count + 1
        title_value = session.title or user_message.strip()[:60]
        conv_payload = (
            artifact_pair[0].model_dump() if artifact_pair is not None else state.convergence_json
        )

        updated = ChatSession.objects.filter(
            pk=session.pk,
            lock_token=lock_token,
        ).update(
            title=title_value,
            active_skill=state.active_skill,
            pending_skill_offer=state.pending_skill_offer,
            stage=state.stage,
            active_consultation_seq=state.consultation_seq,
            last_consultation_end_msg_idx=state.last_consultation_end_msg_idx,
            stopped_consultation_end_msg_idx=state.stopped_consultation_end_msg_idx,
            requires_local_model=state.requires_local_model,
            messages_json=messages_json,
            loaded_references=state.loaded_references,
            citations=state.citations,
            convergence_json=conv_payload,
            last_emergency_reason=state.last_emergency_reason,
            turn_count=next_seq,
            version=F("version") + 1,
            updated_at=timezone.now(),
        )
        if updated == 0:
            raise SessionLockLostError(f"Lock token lost while updating session {session_id!r}.")

        created_artifact_id: int | None = None
        if artifact_pair is not None:
            assessment_obj, report_obj = artifact_pair
            artifact = ConsultationArtifact.objects.create(
                session=session,
                account=account,
                consultation_seq=max(1, state.consultation_seq),
                convergence_mode=report_obj.convergence_mode,
                convergence_json=assessment_obj.model_dump(),
                report_json=report_obj.model_dump(),
                report_markdown=report_obj.to_markdown(),
            )
            created_artifact_id = int(artifact.pk)

        turn = ChatTurn.objects.create(
            turn_id=_generate_turn_id(),
            session=session,
            seq=next_seq,
            mode=turn_mode,
            consultation_seq=state.consultation_seq if turn_mode != "general_chat" else 0,
            user_text=user_message,
            attachments_meta_json=attachments_meta,
            assistant_text=assistant_text,
        )
        job = ObserverJob.objects.create(
            job_id=_generate_observer_job_id(),
            session=session,
            account=account,
            target_turn=turn,
            turn_seq=next_seq,
            status=ObserverJob.Status.PENDING,
        )
        result: dict[str, Any] = {
            "turn_id": turn.turn_id,
            "turn_seq": turn.seq,
            "observer_job_id": job.job_id,
        }
        if created_artifact_id is not None:
            result["artifact_id"] = created_artifact_id
        return result


class ChatRuntimeService:
    """Account-owned persistent chat service wrapping `MainGraphRunner`."""

    def __init__(
        self,
        *,
        model_bundle: ModelBundle | None = None,
        retrieval_service: KnowledgeRetrievalService | None = None,
        skills_dir: Path | None = None,
    ) -> None:
        self._runner = MainGraphRunner(
            model_bundle=model_bundle,
            retrieval_service=retrieval_service,
            skills_dir=skills_dir,
            trace=True,
        )

    async def acquire_turn_session(
        self,
        *,
        account: Account,
        session_id: str | None = None,
        initial_skill: str = "",
    ) -> tuple[ChatSession, str, str, list[dict[str, str]]]:
        session, lock_token, user_instructions, active_items = await _acquire_account_session_lock(
            account=account,
            session_id=session_id,
            initial_skill=initial_skill,
        )
        _IN_PROCESS_ACTIVE_LOCKS[session.session_id] = lock_token
        return session, lock_token, user_instructions, active_items

    async def release_turn_session(self, session_id: str, *, lock_token: str) -> None:
        try:
            await _release_account_session_lock(session_id, lock_token=lock_token)
        finally:
            if _IN_PROCESS_ACTIVE_LOCKS.get(session_id) == lock_token:
                _IN_PROCESS_ACTIVE_LOCKS.pop(session_id, None)

    def stream_turn(
        self,
        *,
        account: Account,
        session: ChatSession,
        lock_token: str,
        user_message: str,
        user_instructions: str = "",
        active_context_items: list[dict[str, str]] | None = None,
        attachments_meta: list[dict[str, Any]] | None = None,
        start_skill: str = "",
        confirm_skill_offer: bool | None = None,
        request_convergence: bool = False,
        generate_report: bool = False,
        stop_consultation: bool = False,
        force_report: bool = False,
    ) -> AsyncIterator[bytes]:
        session_id = session.session_id
        clean_attachments = list(attachments_meta or [])
        committed_turn_meta: dict[str, Any] | None = None

        state = TurnExecutionState(
            session_id=session_id,
            active_skill=session.active_skill,
            pending_skill_offer=session.pending_skill_offer,
            stage=session.stage,
            consultation_seq=session.active_consultation_seq,
            last_consultation_end_msg_idx=session.last_consultation_end_msg_idx,
            stopped_consultation_end_msg_idx=session.stopped_consultation_end_msg_idx,
            requires_local_model=session.requires_local_model,
            raw_history=deserialize_messages(session.messages_json),
            loaded_references=list(session.loaded_references or []),
            citations=list(session.citations or []),
            convergence_json=session.convergence_json,
            last_emergency_reason=session.last_emergency_reason,
            user_instructions=user_instructions,
            active_context_items=list(active_context_items or []),
        )

        async def _on_checkpoint(
            cur_state: TurnExecutionState,
            history: list[ModelMessage],
            assistant_text: str,
            is_emergency: bool,
        ) -> None:
            nonlocal committed_turn_meta
            # Only emergency interrupts commit mid-turn (atomically writing ChatSession + ChatTurn +
            # ObserverJob so crashes/disconnects never lose emergency state). Non-emergency steps
            # commit atomically at turn completion so Stage 3/4 errors never leave half-written state!
            if is_emergency and committed_turn_meta is None:
                committed_turn_meta = await _commit_fenced_turn_and_enqueue_observer(
                    session_id=session_id,
                    account=account,
                    lock_token=lock_token,
                    state=cur_state,
                    messages_json=serialize_messages(history),
                    user_message=user_message,
                    attachments_meta=clean_attachments,
                    assistant_text=assistant_text,
                    turn_mode="emergency_interrupt",
                )

        async def _on_save_artifact(
            cur_state: TurnExecutionState,
            history: list[ModelMessage],
            assessment: ConvergenceAssessment,
            report: ConsultationReport,
            assistant_text: str,
        ) -> int | None:
            nonlocal committed_turn_meta
            committed_turn_meta = await _commit_fenced_turn_and_enqueue_observer(
                session_id=session_id,
                account=account,
                lock_token=lock_token,
                state=cur_state,
                messages_json=serialize_messages(history),
                user_message=user_message,
                attachments_meta=clean_attachments,
                assistant_text=assistant_text,
                turn_mode="skill_consultation",
                artifact_pair=(assessment, report),
            )
            return committed_turn_meta.get("artifact_id")

        async def _on_finalize_turn(
            cur_state: TurnExecutionState,
            history: list[ModelMessage],
            assistant_text: str,
            turn_mode: str,
        ) -> dict[str, Any]:
            nonlocal committed_turn_meta
            if committed_turn_meta is not None:
                return {k: v for k, v in committed_turn_meta.items() if k != "artifact_id"}
            committed_turn_meta = await _commit_fenced_turn_and_enqueue_observer(
                session_id=session_id,
                account=account,
                lock_token=lock_token,
                state=cur_state,
                messages_json=serialize_messages(history),
                user_message=user_message,
                attachments_meta=clean_attachments,
                assistant_text=assistant_text,
                turn_mode=turn_mode,
            )
            return dict(committed_turn_meta)

        async def _on_cleanup() -> None:
            await self.release_turn_session(session_id, lock_token=lock_token)

        return self._runner.stream_turn(
            state=state,
            user_message=user_message,
            start_skill=start_skill,
            confirm_skill_offer=confirm_skill_offer,
            request_convergence=request_convergence,
            generate_report=generate_report,
            stop_consultation=stop_consultation,
            force_report=force_report,
            on_checkpoint=_on_checkpoint,
            on_save_artifact=_on_save_artifact,
            on_finalize_turn=_on_finalize_turn,
            on_cleanup=_on_cleanup,
        )


# Backward-compatible service alias.
ConsultationService = ChatRuntimeService
