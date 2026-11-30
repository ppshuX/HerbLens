"""Routing toolset enabling GeneralAgent to proactively offer embedded Skills without forcing entry."""

from __future__ import annotations

from pydantic_ai import FunctionToolset, RunContext

from agent_runtime.dependencies import HerbLensDeps


def build_routing_toolset() -> FunctionToolset[HerbLensDeps]:
    """Create a FunctionToolset allowing ordinary chat to propose entering a specialized Skill."""
    toolset: FunctionToolset[HerbLensDeps] = FunctionToolset()

    @toolset.tool
    def offer_tcm_consultation(ctx: RunContext[HerbLensDeps], reason: str) -> str:
        """Propose switching into the structured 4-stage TCM consultation (`inquire-tree`).

        Invoke this when the user describes personal symptoms/discomfort in ordinary chat and
        would benefit from a structured multi-turn TCM inquiry + consultation report. Do NOT
        immediately start multi-round questioning before the user agrees.
        """
        clean_reason = (reason or "用户提及个人身体不适，适合进入结构化中医问诊").strip()
        ctx.deps.offered_skill_this_turn = "inquire-tree"
        ctx.deps.tool_audit_log.append(
            {
                "tool": "offer_tcm_consultation",
                "skill": "inquire-tree",
                "reason": clean_reason,
            }
        )
        return (
            "SKILL_OFFER_RECORDED: 已向当前会话登记 `inquire-tree` 专业中医问诊提议。"
            "请先温和回应用户刚提到的情况，并自然询问用户是否愿意进入规范的中医问诊流程（完成后可生成结构化问诊参考报告）；"
            "在用户明确同意前，不要直接展开连环追问。"
        )

    return toolset
