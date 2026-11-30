"""SSE framing, user-safe progress status mapping, and secret-safe error sanitization."""

from __future__ import annotations

import json
import re
from typing import Any

from django.db import DatabaseError
from pydantic import ValidationError
from pydantic_ai.exceptions import (
    ModelAPIError,
    ModelContextWindowExceededError,
    ModelHTTPError,
    OutputTokenLimitExceeded,
    ToolFailedError,
    ToolRetryError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)

from agent_runtime.model_provider import LLMConfigurationError


class SessionBusyError(RuntimeError):
    """Raised when an overlapping request hits a session that is already processing a turn."""


class SessionLockLostError(SessionBusyError):
    """Raised when a slow request's fencing lock_token was superseded before write/commit."""


class SessionNotFoundError(LookupError):
    """Raised when a session_id does not exist or does not belong to the requesting owner."""


# User-facing progress labels hiding tool names, arguments, scores, chunks, and backend details.
USER_SAFE_TOOL_STATUS: dict[str, str] = {
    "offer_tcm_consultation": "正在评估是否建议开启专业问诊……",
    "read_skill_reference": "正在整理问诊思路……",
    "search_shared_knowledge": "正在核对专业资料……",
    "get_knowledge": "正在核对专业资料……",
    "get_source_document": "正在核对文献出处……",
    "trigger_emergency_interrupt": "检测到高风险线索，正在切换安全提示……",
    "mark_user_stop_consultation": "正在处理结束问诊请求……",
    "signal_ready_for_convergence": "正在进入综合收束阶段……",
}

_SECRET_PATTERN = re.compile(r"(?:sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,})", re.IGNORECASE)


def format_sse(event: str, payload: dict[str, Any]) -> bytes:
    """Encode one SSE event frame as UTF-8 bytes."""
    data = json.dumps(payload, ensure_ascii=False)
    return f"event: {event}\ndata: {data}\n\n".encode("utf-8")


def tool_status_label(tool_name: str) -> str:
    """Map an internal tool call to a user-safe progress label."""
    return USER_SAFE_TOOL_STATUS.get(tool_name, "正在整理问诊信息……")


def redact_sensitive_text(text: str) -> str:
    """Strip potential API keys or Bearer tokens from any diagnostic text."""
    return _SECRET_PATTERN.sub("[REDACTED]", text or "")


def sanitize_error_for_client(exc: Exception) -> dict[str, str]:
    """Convert runtime exceptions into safe SSE error payloads without leaking secrets or stacks."""
    if isinstance(exc, SessionLockLostError):
        return {
            "code": "session_lock_lost",
            "message": "本轮处理超时，会话已被新请求接管；为保护历史记录，本次未覆盖保存，请重新发送。",
        }
    if isinstance(exc, SessionBusyError):
        return {
            "code": "session_busy",
            "message": "当前会话正在处理上一条消息，请稍候片刻后再发送。",
        }
    if isinstance(exc, SessionNotFoundError):
        return {
            "code": "session_not_found",
            "message": "未找到对应的问诊会话，请先新建会话或检查会话状态。",
        }
    if isinstance(exc, LLMConfigurationError):
        return {
            "code": "llm_configuration_error",
            "message": "模型服务尚未正确配置，请检查环境变量后重试。",
        }
    if isinstance(exc, (OutputTokenLimitExceeded, UsageLimitExceeded, ModelContextWindowExceededError)):
        return {
            "code": "token_limit_exceeded",
            "message": "本轮模型生成超出长度或配额限制，请尝试精简描述或调整模型长度配置后重试。",
        }
    if isinstance(exc, ValidationError):
        return {
            "code": "report_validation_failed",
            "message": "结构化问诊报告未能通过格式校验，本次未保存不完整报告，请稍后重试。",
        }
    if isinstance(exc, (ToolFailedError, ToolRetryError)):
        return {
            "code": "tool_execution_error",
            "message": "本轮工具调用未能顺利完成，请稍后重试。",
        }
    if isinstance(exc, UnexpectedModelBehavior):
        return {
            "code": "model_output_error",
            "message": "模型输出未能满足本轮工具调用或结构校验要求，请重试。",
        }
    if isinstance(exc, (ModelHTTPError, ModelAPIError)):
        return {
            "code": "model_upstream_error",
            "message": "模型服务暂时不可用或返回异常，请稍后重试。",
        }
    if isinstance(exc, DatabaseError):
        return {
            "code": "database_error",
            "message": "会话存储发生异常，请稍后重试。",
        }
    return {
        "code": "internal_runtime_error",
        "message": "问诊服务处理过程中出现异常，请稍后重试。",
    }
