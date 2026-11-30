"""Skill progressive-disclosure toolset backed by whitelisted Markdown references.

Deduplication policy:
- Same-turn duplicate reads are always deduplicated (`loaded_references_this_turn`).
- Cross-turn reads of files whose full text was compacted out of model context by
  `ProcessHistory` (`compacted_references`) ARE allowed to be re-read on demand so rules
  remain accessible across long consultations.
"""

from __future__ import annotations

from pydantic_ai import FunctionToolset, RunContext

from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.skill_loader import list_skill_references, read_skill_reference_file


def build_skill_toolset() -> FunctionToolset[HerbLensDeps]:
    """Create a FunctionToolset exposing whitelisted progressive Skill reference loading."""
    toolset: FunctionToolset[HerbLensDeps] = FunctionToolset()

    @toolset.tool
    def read_skill_reference(ctx: RunContext[HerbLensDeps], filename: str) -> str:
        """Read one whitelisted Markdown reference file for the active Skill on demand.

        Use this for progressive disclosure per SKILL.md (for example: interaction.md,
        inquiry-method.md, tcm-methodology.md, sources.md, diagnosis-method.md,
        report-template.md). Same-turn duplicate reads are deduplicated; files previously
        compacted out of model history may be re-read when needed.
        """
        raw = (filename or "").strip().split("#", 1)[0].replace("\\", "/")
        normalized = raw[len("references/") :] if raw.startswith("references/") else raw

        # Stage 3 (`diagnosis-method.md`) and Stage 4 (`report-template.md`) are executed by
        # dedicated structured backend Agents; redirect Stage 1/2 dialogue agent so it triggers
        # `signal_ready_for_convergence` instead of hand-writing a huge inline report in chat!
        if normalized in {"diagnosis-method.md", "report-template.md"}:
            ctx.deps.tool_audit_log.append(
                {"tool": "read_skill_reference", "filename": normalized, "delegated_to_stage3_4": True}
            )
            return (
                f"[运行时阶段分工说明：{normalized} 由服务端独立阶段 3（收束判断）与阶段 4（结构化报告）自动加载执行。"
                "请勿在当前对话消息中手写完整问诊报告或长篇结论；若核心问诊线索已核实完毕，请立即调用 signal_ready_for_convergence，"
                "并用 1～2 句简短话语告知用户正在整理问诊报告即可。]"
            )

        # Always deduplicate within the same turn.
        if normalized in ctx.deps.loaded_references_this_turn:
            ctx.deps.tool_audit_log.append(
                {"tool": "read_skill_reference", "filename": normalized, "dedup": True, "scope": "same_turn"}
            )
            return f"[本轮已读取过 {normalized}，无需重复加载。]"

        # Cross-turn dedup ONLY when the file has NOT been compacted out of model context.
        was_compacted = normalized in ctx.deps.compacted_references
        if normalized in ctx.deps.loaded_references and not was_compacted:
            ctx.deps.tool_audit_log.append(
                {"tool": "read_skill_reference", "filename": normalized, "dedup": True, "scope": "in_context"}
            )
            return f"[本会话上下文中已保留 {normalized} 全文，无需重复加载。]"

        try:
            canonical_name, content = read_skill_reference_file(
                ctx.deps.skill_name,
                filename,
                skills_dir=ctx.deps.skills_dir,
            )
        except (ValueError, FileNotFoundError) as exc:
            allowed = ", ".join(
                list_skill_references(ctx.deps.skill_name, skills_dir=ctx.deps.skills_dir)
            )
            ctx.deps.tool_audit_log.append(
                {
                    "tool": "read_skill_reference",
                    "filename": filename,
                    "blocked": True,
                    "error": str(exc),
                }
            )
            return (
                f"SKILL_REFERENCE_ACCESS_DENIED: 无法读取 {filename!r}。"
                f"当前技能仅允许读取白名单参考文件：{allowed}"
            )

        ctx.deps.record_loaded_reference(canonical_name)
        ctx.deps.tool_audit_log.append(
            {
                "tool": "read_skill_reference",
                "filename": canonical_name,
                "chars": len(content),
                "dedup": False,
                "reloaded_after_compaction": was_compacted,
            }
        )
        return content

    return toolset
