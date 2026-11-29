"""Stage 1 (Opening) & Stage 2 (Dynamic Inquiry) streaming consultation Agent."""

from __future__ import annotations

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from agent_runtime.dependencies import ConsultationStage, HerbLensDeps
from agent_runtime.history import build_history_compaction_capability
from agent_runtime.skill_loader import load_skill, read_skill_reference_file
from agent_runtime.tools import (
    build_knowledge_toolset,
    build_safety_toolset,
    build_skill_toolset,
)


def create_consultation_agent(model: Model) -> Agent[HerbLensDeps, str]:
    """Build the multi-turn dialogue Agent executing embedded Markdown Skills dynamically."""
    agent: Agent[HerbLensDeps, str] = Agent(
        model=model,
        deps_type=HerbLensDeps,
        output_type=str,
        toolsets=[
            build_skill_toolset(),
            build_knowledge_toolset(),
            build_safety_toolset(),
        ],
        capabilities=[build_history_compaction_capability()],
        retries=2,
    )

    @agent.instructions
    def inject_skill_and_safety_instructions(ctx: RunContext[HerbLensDeps]) -> str:
        skill = load_skill(ctx.deps.skill_name, skills_dir=ctx.deps.skills_dir)
        _, safety_md = read_skill_reference_file(
            ctx.deps.skill_name,
            "safety-and-limits.md",
            skills_dir=ctx.deps.skills_dir,
        )

        loaded_text = ", ".join(ctx.deps.loaded_references) or "无"
        available_text = ", ".join(skill.available_references) or "无"
        topics_text = ", ".join(skill.routing.local_topics) or "无"
        citations_text = "；".join(ctx.deps.citations_collected) or "暂无"

        if ctx.deps.concluding_this_turn:
            stage_directive = (
                "用户本轮已明确请求进入收束判断或生成问诊报告。\n"
                "- 请先核实本轮是否含新的高风险信号；若无，请简明承接用户本轮补充信息并告知即将进入独立阶段 3 收束判断与报告整理。\n"
                "- 不要在对话轮中手写完整问诊报告，也无需重复读取 report-template.md（后续独立阶段 3/4 将自动完成）。"
            )
        elif ctx.deps.stage == ConsultationStage.OPENING:
            stage_directive = (
                "当前处于【阶段 1：开场】。\n"
                "- 请通过 read_skill_reference 按需读取 interaction.md（以及开始动态选问前所需的 inquiry-method.md / tcm-methodology.md）。\n"
                "- 自然承接用户主诉，简明告知进入中医问诊阶段、流程及最终报告，说明可自由描述或选快捷项，并直接提出第一个动态问诊问题（无需等待确认）。"
            )
        else:
            stage_directive = (
                f"当前处于【阶段 2：动态问诊（stage={ctx.deps.stage}）】。\n"
                "- 禁止重复开场介绍，直接基于已有回答动态推进下一问。\n"
                "- 区分缺少的是“患者事实”还是“专业依据”：缺患者事实时继续一次一问；缺专业依据时先按 sources.md 调用 search_shared_knowledge / get_knowledge / get_source_document。\n"
                "- 检索命中不等于证据充分，务必结合核验状态与患者实际表现审慎追问；若本地资料不足，如实保留缺口。\n"
                "- 若用户回答已足以进入独立阶段 3 收束判断，可调用 signal_ready_for_convergence 并自然说明；若用户明确停止问诊，调用 mark_user_stop_consultation。"
            )

        return (
            "你是 HerbLens（本草之镜）的中医健康咨询助手，正在执行项目内嵌的真实 Markdown Skill。\n\n"
            f"【当前 Skill 总入口：{skill.skill_md_path}】\n"
            f"{skill.skill_md_content}\n\n"
            "【全局最高优先级安全与能力边界：safety-and-limits.md（全过程常驻生效）】\n"
            f"{safety_md}\n\n"
            "【运行时会话状态（动态注入，不重复写入消息历史）】\n"
            f"- 当前阶段：{ctx.deps.stage}\n"
            f"- 可按需渐进读取的白名单参考文件：{available_text}\n"
            f"- 本会话已读取的参考文件（避免重复读取）：{loaded_text}\n"
            f"- 当前 Skill 本地共享知识路由主题（来自 sources.md）：{topics_text}（策略：{skill.routing.retrieval_policy}）\n"
            f"- 本会话已收集专业出处：{citations_text}\n\n"
            "【本轮执行指令】\n"
            f"{stage_directive}\n"
            "- 出现任何疑似急危重、病情迅速恶化或紧急求助线索时，必须立即调用 trigger_emergency_interrupt 并停止常规追问。\n"
            "- 严格遵守“对话优先”原则：不得向用户暴露检索得分、BM25、后端名称、工具原始 JSON 或内部思考过程。"
        )

    return agent
