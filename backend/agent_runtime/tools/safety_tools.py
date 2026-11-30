"""Medical safety interrupt and user-stop toolset for HerbLens Agents."""

from __future__ import annotations

from pydantic_ai import FunctionToolset, RunContext

from agent_runtime.dependencies import ConsultationStage, HerbLensDeps


def build_safety_toolset(*, include_lifecycle_tools: bool = True) -> FunctionToolset[HerbLensDeps]:
    """Create a FunctionToolset exposing hard safety interrupt & optional lifecycle signals."""
    toolset: FunctionToolset[HerbLensDeps] = FunctionToolset()

    @toolset.tool
    async def trigger_emergency_interrupt(ctx: RunContext[HerbLensDeps], reason: str) -> str:
        """Invoke immediately whenever suspected emergency or rapid deterioration is detected.

        Per safety-and-limits.md, this IMMEDIATELY persists emergency termination state to Django
        storage before returning, so subsequent model failures or client disconnects can never
        lose the interrupt state or allow regular report generation.
        """
        clean_reason = (reason or "检测到疑似急危重或病情迅速恶化风险线索").strip()
        ctx.deps.emergency_triggered = True
        ctx.deps.emergency_reason = clean_reason
        ctx.deps.stage = ConsultationStage.EMERGENCY_INTERRUPTED
        ctx.deps.tool_audit_log.append(
            {"tool": "trigger_emergency_interrupt", "reason": clean_reason}
        )
        if ctx.deps.on_emergency_persist is not None:
            await ctx.deps.on_emergency_persist(clean_reason)
        return (
            "EMERGENCY_INTERRUPT_ACTIVE: 服务端已立即持久化急危重安全中断状态，常规问诊报告已被硬门禁禁止。"
            "请立即直接引导用户联系当地急救服务或就近急诊，必要时请身边人协助；不继续常规追问，不等待资料补充。"
        )

    if include_lifecycle_tools:

        @toolset.tool
        def mark_user_stop_consultation(ctx: RunContext[HerbLensDeps], reason: str) -> str:
            """Record that the user explicitly asked to end the routine inquiry early."""
            clean_reason = (reason or "用户主动请求停止常规问诊").strip()
            ctx.deps.user_stopped = True
            ctx.deps.user_stop_reason = clean_reason
            ctx.deps.tool_audit_log.append(
                {"tool": "mark_user_stop_consultation", "reason": clean_reason}
            )
            return (
                "USER_STOP_RECORDED: 已记录用户主动停止问诊。"
                "请礼貌确认停止常规追问，如用户希望基于当前已采集信息整理报告，将按有限收束/用户主动停止处理。"
            )

        @toolset.tool
        def signal_ready_for_convergence(ctx: RunContext[HerbLensDeps], reason: str) -> str:
            """Signal that inquiry coverage is ready to enter independent Stage 3 convergence assessment."""
            clean_reason = (reason or "主要线索与十问歌覆盖复核已完成").strip()
            if ctx.deps.report_declined:
                return "用户本轮已明确拒绝报告，请继续交流。"
            ctx.deps.ready_for_convergence = True
            ctx.deps.ready_for_convergence_reason = clean_reason
            ctx.deps.tool_audit_log.append(
                {"tool": "signal_ready_for_convergence", "reason": clean_reason}
            )
            return (
                "CONVERGENCE_SIGNAL_RECORDED: 已标记进入独立阶段 3 收束判断。"
                "本轮回复请先简明告知用户将进入综合整理阶段，不要在对话轮中直接输出临床确诊或替代结构化报告。"
            )

    return toolset
