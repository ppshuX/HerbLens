"""Stateless, zero-persistence Temporary Mode service for HerbLens (`POST /api/chat/temporary/stream/`).

Security & lifecycle guarantees:
1. Zero DB writes: creates NO Account, NO django_session, NO ChatSession, NO ChatTurn,
   NO ChatContextItem, NO ConsultationArtifact, and NO ObserverJob.
2. Untrusted client defense:
   - Strictly rejects any client-supplied raw `messages`, `history`, `assistant` turns,
     `system` prompts, `tool_calls`, `tool_return`, `citations`, or unsigned `state` fields.
   - Multi-turn continuity relies EXCLUSIVELY on `ephemeral_token`, compressed and HMAC-SHA256
     signed by Django `signing.dumps(..., salt=EPHEMERAL_SIGNING_SALT)` (`max_age=86400`).
   - Reconstructs Pydantic AI history strictly as clean `[ModelRequest(UserPromptPart), ModelResponse(TextPart)]`
     pairs from server-signed `verified_turns`, enforcing turn count and character caps.
"""

from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from django.core import signing
from pydantic import ValidationError
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, TextPart, UserPromptPart

from agent_runtime.conversation_service import MainGraphRunner, TurnExecutionState
from agent_runtime.dependencies import ConsultationStage
from agent_runtime.knowledge_retrieval import KnowledgeRetrievalService
from agent_runtime.model_provider import ModelBundle
from agent_runtime.schemas import validate_attachments_payload


EPHEMERAL_SIGNING_SALT = "herblens.ephemeral.state.v1"
EPHEMERAL_MAX_AGE_SECONDS = 24 * 60 * 60
MAX_USER_MESSAGE_CHARS = 4000
MAX_EPHEMERAL_TOKEN_CHARS = 32768
MAX_EPHEMERAL_TURNS = 24
MAX_EPHEMERAL_TOTAL_CHARS = 24000

ALLOWED_TEMPORARY_REQUEST_KEYS = frozenset(
    {
        "message",
        "ephemeral_token",
        "attachments",
        "start_skill",
        "confirm_skill_offer",
        "request_convergence",
        "generate_report",
        "stop_consultation",
        "force_report",
    }
)


class TemporaryInputValidationError(ValueError):
    """Raised when a temporary chat request fails input limits, field allowlist, or HMAC verification."""

    def __init__(self, message: str, *, code: str = "invalid_temporary_request") -> None:
        super().__init__(message)
        self.code = code


def pack_ephemeral_token(
    *,
    state: TurnExecutionState,
    verified_turns: list[dict[str, str]],
    last_consultation_end_turn_idx: int,
    stopped_consultation_end_turn_idx: int = 0,
) -> str:
    """Compress and HMAC-sign verified stateless conversation state."""
    trimmed_turns = list(verified_turns)
    end_turn_idx = max(0, int(last_consultation_end_turn_idx))
    stopped_end_turn_idx = max(0, int(stopped_consultation_end_turn_idx))

    while len(trimmed_turns) > MAX_EPHEMERAL_TURNS:
        trimmed_turns.pop(0)
        end_turn_idx = max(0, end_turn_idx - 1)
        stopped_end_turn_idx = max(0, stopped_end_turn_idx - 1)

    while (
        len(trimmed_turns) > 1
        and sum(len(t.get("u", "")) + len(t.get("a", "")) for t in trimmed_turns)
        > MAX_EPHEMERAL_TOTAL_CHARS
    ):
        trimmed_turns.pop(0)
        end_turn_idx = max(0, end_turn_idx - 1)
        stopped_end_turn_idx = max(0, stopped_end_turn_idx - 1)

    envelope = {
        "v": 1,
        "sid": state.session_id,
        "local_only": state.requires_local_model,
        "sk": state.active_skill,
        "po": state.pending_skill_offer,
        "st": state.stage,
        "cs": state.consultation_seq,
        "ce": end_turn_idx,
        "se": stopped_end_turn_idx,
        "lr": list(state.loaded_references)[:12],
        "ci": list(state.citations)[:20],
        "er": state.last_emergency_reason[:300],
        "turns": trimmed_turns,
    }
    return signing.dumps(envelope, salt=EPHEMERAL_SIGNING_SALT, compress=True)


def unpack_ephemeral_token(
    token: str,
) -> tuple[TurnExecutionState, list[dict[str, str]], int, int]:
    """Verify HMAC signature & timestamp of `ephemeral_token` and restore `TurnExecutionState`."""
    if len(token) > MAX_EPHEMERAL_TOKEN_CHARS:
        raise TemporaryInputValidationError(
            "ephemeral_token exceeds maximum allowed size",
            code="ephemeral_token_too_large",
        )
    try:
        envelope = signing.loads(
            token,
            salt=EPHEMERAL_SIGNING_SALT,
            max_age=EPHEMERAL_MAX_AGE_SECONDS,
        )
    except signing.SignatureExpired as exc:
        raise TemporaryInputValidationError(
            "ephemeral_token has expired; please start a fresh temporary chat",
            code="ephemeral_token_expired",
        ) from exc
    except signing.BadSignature as exc:
        raise TemporaryInputValidationError(
            "ephemeral_token signature verification failed",
            code="ephemeral_token_tampered",
        ) from exc

    if not isinstance(envelope, dict) or envelope.get("v") != 1:
        raise TemporaryInputValidationError(
            "invalid ephemeral_token payload version",
            code="ephemeral_token_invalid",
        )

    raw_turns = envelope.get("turns", [])
    if not isinstance(raw_turns, list):
        raise TemporaryInputValidationError(
            "corrupted turns in ephemeral_token",
            code="ephemeral_token_invalid",
        )

    verified_turns: list[dict[str, str]] = []
    reconstructed_messages: list[ModelMessage] = []
    for entry in raw_turns[:MAX_EPHEMERAL_TURNS]:
        if not isinstance(entry, dict):
            continue
        u_txt = str(entry.get("u", "")).strip()
        a_txt = str(entry.get("a", "")).strip()
        if not u_txt:
            continue
        verified_turns.append({"u": u_txt, "a": a_txt})
        reconstructed_messages.append(ModelRequest(parts=[UserPromptPart(content=u_txt)]))
        reconstructed_messages.append(ModelResponse(parts=[TextPart(content=a_txt)]))

    end_turn_idx = max(0, min(int(envelope.get("ce", 0) or 0), len(verified_turns)))
    stopped_end_turn_idx = max(0, min(int(envelope.get("se", 0) or 0), len(verified_turns)))
    loaded_refs = [str(x) for x in (envelope.get("lr") or []) if isinstance(x, str)]
    # Prior-turn tool returns are omitted from `turns` to keep `ephemeral_token` compact;
    # mark `loaded_refs` as precompacted so `read_skill_reference` permits cross-turn re-reading!
    state = TurnExecutionState(
        session_id=str(envelope.get("sid") or f"tmp-{secrets.token_urlsafe(12)}"),
        active_skill=str(envelope.get("sk") or ""),
        pending_skill_offer=str(envelope.get("po") or ""),
        stage=str(envelope.get("st") or ConsultationStage.IDLE),
        consultation_seq=max(0, int(envelope.get("cs", 0) or 0)),
        last_consultation_end_msg_idx=end_turn_idx * 2,
        stopped_consultation_end_msg_idx=stopped_end_turn_idx * 2,
        raw_history=reconstructed_messages,
        # Earlier tokens kept dialogue without the tool results needed to establish its rights.
        requires_local_model=envelope.get("local_only", bool(verified_turns)),
        loaded_references=loaded_refs,
        precompacted_references=set(loaded_refs),
        citations=[str(x) for x in (envelope.get("ci") or []) if isinstance(x, str)],
        last_emergency_reason=str(envelope.get("er") or ""),
    )
    return state, verified_turns, end_turn_idx, stopped_end_turn_idx


def validate_temporary_request_body(body: dict[str, Any]) -> dict[str, Any]:
    """Validate temporary chat JSON body and reject any untrusted history/tool/state fields."""
    unexpected = sorted(set(body.keys()) - ALLOWED_TEMPORARY_REQUEST_KEYS)
    if unexpected:
        raise TemporaryInputValidationError(
            f"Untrusted or unsupported fields rejected in temporary mode: {', '.join(unexpected)}",
            code="untrusted_fields_rejected",
        )

    raw_message = body.get("message")
    if not isinstance(raw_message, str) or not raw_message.strip():
        raise TemporaryInputValidationError(
            "message must be a non-empty string",
            code="invalid_message",
        )
    user_message = raw_message.strip()
    if len(user_message) > MAX_USER_MESSAGE_CHARS:
        raise TemporaryInputValidationError(
            f"message exceeds maximum length of {MAX_USER_MESSAGE_CHARS} characters",
            code="message_too_long",
        )

    raw_token = body.get("ephemeral_token")
    ephemeral_token: str | None = None
    if raw_token is not None:
        if not isinstance(raw_token, str):
            raise TemporaryInputValidationError(
                "ephemeral_token must be a string when provided",
                code="invalid_ephemeral_token",
            )
        ephemeral_token = raw_token.strip() or None

    try:
        attachments = validate_attachments_payload(body.get("attachments"))
    except (ValueError, ValidationError) as exc:
        raise TemporaryInputValidationError(
            f"invalid attachments descriptor: {exc}",
            code="invalid_attachments",
        ) from exc

    raw_start_skill = body.get("start_skill", "")
    if raw_start_skill is None:
        raw_start_skill = ""
    if not isinstance(raw_start_skill, str) or raw_start_skill.strip() not in {"", "inquire-tree"}:
        raise TemporaryInputValidationError(
            "start_skill must be empty or 'inquire-tree'",
            code="invalid_start_skill",
        )

    raw_confirm = body.get("confirm_skill_offer")
    if raw_confirm is not None and not isinstance(raw_confirm, bool):
        raise TemporaryInputValidationError(
            "confirm_skill_offer must be a boolean when provided",
            code="invalid_flag",
        )

    bool_flags: dict[str, bool] = {}
    for key in ("request_convergence", "generate_report", "stop_consultation", "force_report"):
        val = body.get(key, False)
        if not isinstance(val, bool):
            raise TemporaryInputValidationError(f"{key} must be a boolean", code="invalid_flag")
        bool_flags[key] = val

    unpacked: tuple[TurnExecutionState, list[dict[str, str]], int, int] | None = None
    if ephemeral_token is not None:
        unpacked = unpack_ephemeral_token(ephemeral_token)

    return {
        "user_message": user_message,
        "ephemeral_token": ephemeral_token,
        "unpacked": unpacked,
        "attachments": attachments,
        "start_skill": raw_start_skill.strip(),
        "confirm_skill_offer": raw_confirm,
        **bool_flags,
    }


class TemporaryChatService:
    """Stateless wrapper around `MainGraphRunner` producing signed `ephemeral_token` with 0 DB writes."""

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
        )

    def stream_temporary_turn(self, *, validated_request: dict[str, Any]) -> AsyncIterator[bytes]:
        unpacked = validated_request.get("unpacked")
        if unpacked is not None:
            state, verified_turns, prev_end_turn_idx, prev_stopped_end_turn_idx = unpacked
        elif validated_request.get("ephemeral_token"):
            state, verified_turns, prev_end_turn_idx, prev_stopped_end_turn_idx = (
                unpack_ephemeral_token(validated_request["ephemeral_token"])
            )
        else:
            state = TurnExecutionState(session_id=f"tmp-{secrets.token_urlsafe(12)}")
            verified_turns = []
            prev_end_turn_idx = 0
            prev_stopped_end_turn_idx = 0

        initial_msg_count = len(state.raw_history)
        user_message: str = validated_request["user_message"]

        async def _on_finalize_turn(
            cur_state: TurnExecutionState,
            _history: list[ModelMessage],
            assistant_text: str,
            _turn_mode: str,
        ) -> dict[str, Any]:
            next_turns = [*verified_turns, {"u": user_message, "a": assistant_text}]
            if cur_state.last_consultation_end_msg_idx > initial_msg_count:
                new_end_turn_idx = len(next_turns)
            elif cur_state.last_consultation_end_msg_idx != prev_end_turn_idx * 2:
                new_end_turn_idx = cur_state.last_consultation_end_msg_idx // 2
            else:
                new_end_turn_idx = prev_end_turn_idx

            if cur_state.stopped_consultation_end_msg_idx == 0:
                new_stopped_end_turn_idx = 0
            elif cur_state.stopped_consultation_end_msg_idx > initial_msg_count:
                new_stopped_end_turn_idx = len(next_turns)
            else:
                new_stopped_end_turn_idx = prev_stopped_end_turn_idx

            signed_token = pack_ephemeral_token(
                state=cur_state,
                verified_turns=next_turns,
                last_consultation_end_turn_idx=new_end_turn_idx,
                stopped_consultation_end_turn_idx=new_stopped_end_turn_idx,
            )
            return {
                "temporary": True,
                "ephemeral_token": signed_token,
            }

        return self._runner.stream_turn(
            state=state,
            user_message=user_message,
            start_skill=validated_request["start_skill"],
            confirm_skill_offer=validated_request["confirm_skill_offer"],
            request_convergence=validated_request["request_convergence"],
            generate_report=validated_request["generate_report"],
            stop_consultation=validated_request["stop_consultation"],
            force_report=validated_request["force_report"],
            on_checkpoint=None,
            on_save_artifact=None,
            on_finalize_turn=_on_finalize_turn,
            on_cleanup=None,
        )
