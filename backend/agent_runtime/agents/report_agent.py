"""Independent Stage 4 (Structured Report Narrative) Agent per report-template.md.

Responsibility boundary:
  Stage 4 ReportAgent outputs ONLY `ReportNarrativeFields` (Modules 1–5 factual record fields
  and safety notice). Modules 6–7 (key facts, pending items, convergence mode, syndrome analysis,
  candidate tendencies, grounded references, and limitations) are copied verbatim from the
  validated Stage 3 `ConvergenceAssessment` in Python code so Stage 4 cannot re-diagnose,
  fabricate unconsulted references, or strengthen conclusions.
"""

from __future__ import annotations

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.schemas import ReportNarrativeFields
from agent_runtime.skill_loader import read_skill_reference_file


def create_report_agent(model: Model) -> Agent[HerbLensDeps, ReportNarrativeFields]:
    """Create the structured Stage 4 Report Agent outputting narrative/record fields only."""
    agent: Agent[HerbLensDeps, ReportNarrativeFields] = Agent(
        model=model,
        deps_type=HerbLensDeps,
        output_type=ReportNarrativeFields,
        retries=2,
    )

    @agent.instructions
    def inject_report_template_contract(ctx: RunContext[HerbLensDeps]) -> str:
        _, report_md = read_skill_reference_file(
            ctx.deps.skill_name,
            "report-template.md",
            skills_dir=ctx.deps.skills_dir,
        )
        return (
            "你正在执行 HerbLens inquire-tree 的【独立阶段 4：问诊事实记录整理】，"
            "仅输出符合 ReportNarrativeFields Schema 的客观病历事实栏目（一～五及安全提示）。\n\n"
            "【核心职责边界】\n"
            "- 第六、七模块（问诊小结、收束情况、辨证倾向分析、专业依据与判断局限）由服务端直接复用已校验的阶段 3 收束结果，你无需也不能重新诊断或改写结论。\n"
            "- 严禁编造任何未采集的望诊、闻诊、切诊或未询问维度的信息；线上未取得项目须明确标注“未取得”。\n"
            "- 明确区分用户自述、明确否认、未询问、未注意及未取得信息，存在未解决矛盾时如实分别记录。\n"
            "- 不得泄露任何内部检索参数或技术日志。\n"
            "- 【精简去重原则】：文字务必凝练克制、去套话——`chief_complaint` 一句话（≤25 字），`present_illness` 合并同类症状（≤120 字），`four_diagnostics` 未采集项直接填“未取得”（勿附加长句免责声明），`inquiry_highlights` 仅列本次实际问及的关键维度（每项结果 ≤20 字）。\n\n"
            "【报告生成规范 report-template.md】\n"
            f"{report_md}"
        )

    return agent
