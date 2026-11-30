"""Minimal Agent Runtime orchestration harness proving the end-to-end Knowledge chain.

Executes the verified runtime chain:
  user_query -> embedded Skill + sources.md -> Agent knowledge-need judgment ->
  unified Knowledge Retrieval -> internal Agent work material -> user-facing response
  (hiding internal retrieval scores/logs while keeping optional source citations).

Honest boundary:
  This MVP harness does NOT call an external LLM API or render a Vue 3 web UI; it uses
  deterministic synthesis to test and verify the real Skill -> Runtime -> Knowledge contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Sequence

from agent_runtime.knowledge_retrieval import (
    DocumentDetail,
    KnowledgeHit,
    KnowledgeRetrievalService,
    RetrievalResult,
)
from agent_runtime.skill_loader import LoadedSkill, load_skill


@dataclass(frozen=True)
class AgentWorkMaterial:
    """Internal working bundle given to the Agent; NEVER dumped raw to end users."""

    skill_name: str
    sources_md_path: str
    retrieval_result: RetrievalResult
    referenced_documents: list[DocumentDetail] = field(default_factory=list)
    escalate_to_external_authority: bool = False
    external_authority_guidance: str = ""


@dataclass(frozen=True)
class ConsultationTurnOutcome:
    """Result of one runtime turn separating user-facing answer from internal work material."""

    user_response: str
    citations: list[str]
    needs_external_search: bool
    uncertainty_preserved: bool
    llm_connected: bool
    work_material: AgentWorkMaterial


def run_knowledge_assisted_turn(
    *,
    skill_name: str,
    user_query: str,
    topics: Sequence[str] | None = None,
    limit: int = 3,
    retrieval_service: KnowledgeRetrievalService | None = None,
) -> ConsultationTurnOutcome:
    """Run one deterministic knowledge-assisted turn through Skill -> sources.md -> Retrieval."""
    skill: LoadedSkill = load_skill(skill_name)
    service = retrieval_service or KnowledgeRetrievalService()

    # Skill's sources.md guides local-first retrieval; Agent invokes unified Runtime retrieval.
    retrieval = service.search_knowledge(
        query=user_query,
        topics=topics,
        limit=limit,
    )

    referenced_docs: list[DocumentDetail] = []
    seen_doc_ids: set[str] = set()
    citations: list[str] = []

    for hit in retrieval.hits:
        for src in hit.sources:
            if src.doc_id not in seen_doc_ids:
                seen_doc_ids.add(src.doc_id)
                doc_detail = service.get_document(src.doc_id)
                if doc_detail is not None:
                    referenced_docs.append(doc_detail)
                loc = " ".join(part for part in [src.section, src.page_range] if part)
                label = f"{src.title}（{loc}）" if loc else src.title
                citations.append(label)

    if retrieval.sufficient_local_hits and retrieval.hits:
        primary: KnowledgeHit = retrieval.hits[0]
        citation_line = "；".join(citations[:3])
        user_response = (
            f"结合当前已核验的中医专业资料，围绕您关心的问题整理要点如下：\n"
            f"- 核心参考（{primary.title}）：{primary.excerpt}\n"
            f"- 边界与不确定性说明：以上内容仅用于问诊信息核对与健康参考，线上缺少舌象、脉象及线下检查，不构成临床确诊或处方建议；如出现报警征象或持续加重，请及时线下就医。\n"
            f"- 参考依据：{citation_line}"
        )
        work = AgentWorkMaterial(
            skill_name=skill.name,
            sources_md_path=skill.routing.sources_path,
            retrieval_result=retrieval,
            referenced_documents=referenced_docs,
            escalate_to_external_authority=False,
            external_authority_guidance="",
        )
        return ConsultationTurnOutcome(
            user_response=user_response,
            citations=citations,
            needs_external_search=False,
            uncertainty_preserved=True,
            llm_connected=False,
            work_material=work,
        )

    # Local knowledge insufficient -> escalate per Skill's sources.md external authority rules.
    can_escalate = skill.routing.external_escalation_enabled
    guidance = (
        "按 sources.md 外部权威查证规则：优先核查官方学会共识、正式期刊或国家标准公开平台；"
        "未取得正式原文前不以搜索摘要或科普转载替代依据。"
        if can_escalate
        else "当前技能配置未开启外部查证，应直接如实说明本地依据不足。"
    )
    user_response = (
        "当前本地已核验专业资料中暂未覆盖您提出的具体病证鉴别内容，因此暂不能给出可靠的辨证倾向结论。"
        "如需进一步分析，系统需先核查权威官方指南、教材或国家标准原文；在证据充分前，不会强行拼凑结论，"
        "如不适持续或伴随明显警示表现，建议及时线下面诊。"
    )
    work = AgentWorkMaterial(
        skill_name=skill.name,
        sources_md_path=skill.routing.sources_path,
        retrieval_result=retrieval,
        referenced_documents=[],
        escalate_to_external_authority=can_escalate,
        external_authority_guidance=guidance,
    )
    return ConsultationTurnOutcome(
        user_response=user_response,
        citations=[],
        needs_external_search=can_escalate,
        uncertainty_preserved=True,
        llm_connected=False,
        work_material=work,
    )
