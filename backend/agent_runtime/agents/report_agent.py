"""Independent Stage 4 (Structured Report Formatting) Agent per report-template.md.

Responsibility boundary:
  Report Agent ONLY organizes and formats the already-completed Stage 3 ConvergenceAssessment
  and factual dialogue record into the validated 7-module ConsultationReport. It MUST NOT
  re-diagnose, invent unacquired four-diagnostic observations, or override uncertainty.
"""

from __future__ import annotations

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.schemas import ConsultationReport
from agent_runtime.skill_loader import read_skill_reference_file


def create_report_agent(model: Model) -> Agent[HerbLensDeps, ConsultationReport]:
    """Create the structured Stage 4 Report Agent outputting validated ConsultationReport."""
    agent: Agent[HerbLensDeps, ConsultationReport] = Agent(
        model=model,
        deps_type=HerbLensDeps,
        output_type=ConsultationReport,
        retries=2,
    )

    @agent.instructions
    def inject_report_template_contract(ctx: RunContext[HerbLensDeps]) -> str:
        _, report_md = read_skill_reference_file(
            ctx.deps.skill_name,
            "report-template.md",
            skills_dir=ctx.deps.skills_dir,
        )
        cites = "；".join(ctx.deps.citations_collected) or "无已查阅本地来源（须如实说明专业依据局限）"
        return (
            "你正在执行 HerbLens inquire-tree 的【独立阶段 4：生成结构化问诊报告】，"
            "输出严格符合 ConsultationReport Schema 的七模块报告。\n\n"
            "【核心职责边界】\n"
            "- 你只负责整理与呈现已经完成的阶段 3 收束判断（ConvergenceAssessment）和真实问诊事实，严禁重新诊断或改写结论确定性。\n"
            "- 严禁编造任何未采集的望诊、闻诊、切诊或未询问维度的信息；线上未取得项目须明确标注“未取得”。\n"
            "- 明确区分用户自述、专业倾向判断、明确否认、未询问、未注意及未取得信息。\n"
            "- 保留全部实际查阅的专业出处与局限性说明，不得泄露任何内部检索得分或技术日志。\n"
            f"- 本会话已记录的核验出处：{cites}\n\n"
            "【报告生成规范 report-template.md】\n"
            f"{report_md}"
        )

    return agent
