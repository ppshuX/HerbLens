"""Skill progressive-disclosure toolset backed by whitelisted Markdown references."""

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
        report-template.md). Files already read in this session are deduplicated.
        """
        raw = (filename or "").strip().split("#", 1)[0].replace("\\", "/")
        normalized = raw[len("references/") :] if raw.startswith("references/") else raw

        if normalized in ctx.deps.loaded_references:
            ctx.deps.tool_audit_log.append(
                {"tool": "read_skill_reference", "filename": normalized, "dedup": True}
            )
            return f"[本会话已读取过 {normalized}，无需重复加载。]"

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
            }
        )
        return content

    return toolset
