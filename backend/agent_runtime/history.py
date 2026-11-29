"""Message serialization, Pydantic AI HistoryProcessor compaction, and clean transcript extraction.

Key invariant:
  Model-context compaction NEVER mutates or deletes the raw historical messages persisted in
  Django's ChatSession.messages_json. Compaction runs purely on the ephemeral message list sent
  to the model on each request.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, Sequence

from pydantic_ai import RunContext
from pydantic_ai.capabilities import ProcessHistory
from pydantic_ai.messages import (
    ModelMessage,
    ModelMessagesTypeAdapter,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolReturnPart,
    UserPromptPart,
)

from agent_runtime.dependencies import HerbLensDeps


COMPACTABLE_TOOL_NAMES = frozenset(
    {
        "read_skill_reference",
        "get_knowledge",
        "search_shared_knowledge",
        "get_source_document",
    }
)

DEFAULT_COMPACT_CHAR_THRESHOLD = 450


def serialize_messages(messages: Sequence[ModelMessage]) -> str:
    """Serialize Pydantic AI ModelMessage sequence into UTF-8 JSON for Django storage."""
    return ModelMessagesTypeAdapter.dump_json(list(messages)).decode("utf-8")


def deserialize_messages(raw_json: str | None) -> list[ModelMessage]:
    """Restore persisted Pydantic AI ModelMessage sequence from Django storage."""
    text = (raw_json or "").strip()
    if not text or text == "[]":
        return []
    return list(ModelMessagesTypeAdapter.validate_json(text))


def _last_user_prompt_index(messages: Sequence[ModelMessage]) -> int:
    """Find the index of the latest ModelRequest containing a UserPromptPart (start of current turn)."""
    for idx in range(len(messages) - 1, -1, -1):
        msg = messages[idx]
        if isinstance(msg, ModelRequest) and any(isinstance(p, UserPromptPart) for p in msg.parts):
            return idx
    return len(messages)


def _compact_tool_return_content(tool_name: str, content: Any) -> str:
    raw_text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False)
    first_line = next((line.strip() for line in raw_text.splitlines() if line.strip()), "")
    preview = first_line[:120]
    if tool_name == "read_skill_reference":
        return (
            f"[历史轮次已读取 Skill 参考文档（原长 {len(raw_text)} 字符），正文已归档至完整会话日志；"
            f"首行标题：{preview}。若本轮确实需要细查特定条目可再按需核对。]"
        )
    if tool_name in {"search_shared_knowledge", "get_knowledge", "get_source_document"}:
        return (
            f"[历史轮次已完成共享知识库查证（{tool_name}，原长 {len(raw_text)} 字符），"
            f"详细正文已归档，引用已登记于会话元数据；首行摘要：{preview}]"
        )
    return f"[历史工具输出已压缩（{tool_name}，原长 {len(raw_text)} 字符）]"


def compact_history_for_model(
    ctx: RunContext[HerbLensDeps] | None,
    messages: list[ModelMessage],
    *,
    char_threshold: int = DEFAULT_COMPACT_CHAR_THRESHOLD,
) -> list[ModelMessage]:
    """Pydantic AI HistoryProcessor that prunes oversized prior-turn Skill/Knowledge tool returns.

    - Keeps ALL parts in the current active turn (at or after the latest UserPromptPart) intact so
      the model sees the full Markdown or Knowledge payload it just fetched in the current loop.
    - Replaces bulky historical tool returns from earlier turns with compact non-destructive copies,
      preventing context bloat and token-limit failures without modifying persisted DB history.
    """
    if not messages:
        return messages

    cutoff = _last_user_prompt_index(messages)
    compacted: list[ModelMessage] = []

    for idx, msg in enumerate(messages):
        if idx >= cutoff or not isinstance(msg, ModelRequest):
            compacted.append(msg)
            continue

        new_parts = []
        changed = False
        for part in msg.parts:
            if isinstance(part, ToolReturnPart) and part.tool_name in COMPACTABLE_TOOL_NAMES:
                raw_len = (
                    len(part.content)
                    if isinstance(part.content, str)
                    else len(json.dumps(part.content, ensure_ascii=False))
                )
                if raw_len > char_threshold:
                    new_parts.append(
                        replace(
                            part,
                            content=_compact_tool_return_content(part.tool_name, part.content),
                        )
                    )
                    changed = True
                    continue
            new_parts.append(part)

        if changed:
            compacted.append(replace(msg, parts=new_parts))
        else:
            compacted.append(msg)

    return compacted


def build_history_compaction_capability(
    *, char_threshold: int = DEFAULT_COMPACT_CHAR_THRESHOLD
) -> ProcessHistory[HerbLensDeps]:
    """Return a Pydantic AI ProcessHistory capability configured for HerbLens."""

    def _processor(ctx: RunContext[HerbLensDeps], messages: list[ModelMessage]) -> list[ModelMessage]:
        return compact_history_for_model(ctx, messages, char_threshold=char_threshold)

    return ProcessHistory(processor=_processor)


def extract_clean_dialogue_transcript(messages: Sequence[ModelMessage]) -> str:
    """Extract only clean User <-> Assistant dialogue turns, omitting Skill Markdown & ThinkingParts.

    Used as compact, clean factual input for Stage 3 ConvergenceAgent and Stage 4 ReportAgent so
    dozens of KB of historical Skill Markdown tool returns are never resent to structured-output models.
    """
    lines: list[str] = []
    turn_idx = 0
    for msg in messages:
        if isinstance(msg, ModelRequest):
            user_chunks: list[str] = []
            for part in msg.parts:
                if isinstance(part, UserPromptPart):
                    if isinstance(part.content, str) and part.content.strip():
                        user_chunks.append(part.content.strip())
            if user_chunks:
                turn_idx += 1
                lines.append(f"【用户 第{turn_idx}轮】\n" + "\n".join(user_chunks))
        elif isinstance(msg, ModelResponse):
            assistant_chunks: list[str] = []
            for part in msg.parts:
                # Explicitly ignore ThinkingPart and ToolCallPart; keep only user-visible TextPart.
                if isinstance(part, TextPart) and part.content.strip():
                    assistant_chunks.append(part.content.strip())
            if assistant_chunks:
                lines.append("【问诊助手】\n" + "\n".join(assistant_chunks))

    return "\n\n".join(lines) if lines else "（当前会话尚无多轮问答记录）"
