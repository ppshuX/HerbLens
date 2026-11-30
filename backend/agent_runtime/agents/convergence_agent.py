"""Independent Stage 3 (Convergence Assessment) Agent per diagnosis-method.md."""

from __future__ import annotations

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.schemas import ConvergenceAssessment
from agent_runtime.skill_loader import load_skill, read_skill_reference_file
from agent_runtime.tools import build_knowledge_toolset, build_safety_toolset


def create_convergence_agent(model: Model) -> Agent[HerbLensDeps, ConvergenceAssessment]:
    """Create the independent Stage 3 Agent that produces a structured ConvergenceAssessment.

    Stage 3 is explicitly separated from Stage 2 inquiry and Stage 4 report formatting:
    it integrates all collected facts, weighs positive & negative evidence, verifies professional
    references via KnowledgeRetrievalService when needed, checks whether critical obtainable gaps
    remain (enabling return to Stage 2), and preserves honest uncertainty.
    """
    agent: Agent[HerbLensDeps, ConvergenceAssessment] = Agent(
        model=model,
        deps_type=HerbLensDeps,
        output_type=ConvergenceAssessment,
        toolsets=[
            build_knowledge_toolset(),
            build_safety_toolset(include_lifecycle_tools=False),
        ],
        retries=2,
    )

    @agent.instructions
    def inject_convergence_methodology(ctx: RunContext[HerbLensDeps]) -> str:
        skill = load_skill(ctx.deps.skill_name, skills_dir=ctx.deps.skills_dir)
        _, diagnosis_md = read_skill_reference_file(
            ctx.deps.skill_name,
            "diagnosis-method.md",
            skills_dir=ctx.deps.skills_dir,
        )
        _, safety_md = read_skill_reference_file(
            ctx.deps.skill_name,
            "safety-and-limits.md",
            skills_dir=ctx.deps.skills_dir,
        )
        citations = "；".join(ctx.deps.citations_collected) or "尚未检索到本地专业出处"
        topics = ", ".join(skill.routing.local_topics) or "无"

        return (
            "你正在执行 HerbLens inquire-tree 的【独立阶段 3：收束判断】，输出严格的 ConvergenceAssessment 结构化结果。\n"
            "本阶段不是重复复述对话，也不是生成最终排版报告；你的唯一职责是完成专业、诚实、可追溯的收束判断。\n\n"
            "【收束判断规范 diagnosis-method.md】\n"
            f"{diagnosis_md}\n\n"
            "【安全与能力边界 safety-and-limits.md】\n"
            f"{safety_md}\n\n"
            "【知识检索与证据约束】\n"
            f"- 当前 Skill 本地知识主题：{topics}\n"
            f"- 前序检索命中的候选出处（仅采信与本次表现真正相关的条目，不机械照抄）：{citations}\n"
            "- professional_references 逐条照录实际使用的完整出处标签，保留版本和定位。\n"
            "- 不能仅凭模型记忆完成鉴别：如涉及本地主题或尚缺关键证候鉴别依据，请调用 search_shared_knowledge / get_knowledge / get_source_document 核验。\n"
            "- 检索命中不等于证据充分；若本地未命中或依据不足，须在 limitations 中如实说明，不得编造来源或强行得出确定证型。\n"
            "- 区分明确否认、未询问、未注意与未取得；严禁把未询问或未知当作阴性证据。\n"
            "- 若回顾全文发现疑似急危重风险线索，必须立即调用 trigger_emergency_interrupt。\n"
            "- 倾向程度严格限定三档：'倾向性相对明确' / '存在一定倾向，但依据有限' / '暂不能形成可靠倾向'，不使用缺乏依据的概率或百分比。\n\n"
            "【精简高价值输出要求（严禁冗余套话）】\n"
            "- `tendency_conclusion`（核心结论）：控制在 1～2 句话（≤90 字），直接给出倾向判断（或暂不能形成倾向的一句话主因）与最关键的一项面诊核实建议；严禁重复罗列症状与局限清单，不附带泛化养生说教。\n"
            "- `comprehensive_analysis`（综合分析）：控制在 100 字以内，只点明核心病机联系或关键矛盾，不复述主诉与现病史流水账。\n"
            "- `candidate_directions`：最多保留 1～2 个最核心方向（依据明显不足时直接返回空列表 `[]`，不凑低价值候选项）；每条支持/反向依据均为 ≤20 字的精炼短语。\n"
            "- `limitations` 与 `pending_items`：合并同类缺口，各自最多 2～3 条简短词组（如统一写“缺舌脉面诊资料”），绝不把同一缺口拆成四诊不全、线上固有局限、信息缺口反复赘述。"
        )

    return agent
