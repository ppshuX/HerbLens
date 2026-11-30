"""Pydantic v2 structured schemas for Stage 3 Convergence & Stage 4 Consultation Report.

Aligned directly with:
- skills/inquire-tree/references/diagnosis-method.md (Stage 3 independent convergence)
- skills/inquire-tree/references/report-template.md (Stage 4 seven-module report)

Evidence & separation guarantee:
- Stage 3 outputs ConvergenceAssessment, whose `professional_references` are grounded strictly
  against actually retrieved session citations via `ground_convergence_assessment()`.
- Stage 4 ReportAgent outputs ONLY `ReportNarrativeFields` (Modules 1–5 + safety notice);
  Modules 6–7 (key facts, pending items, convergence mode, and full syndrome analysis) are
  assembled deterministically from the validated Stage 3 ConvergenceAssessment so Stage 4
  can never fabricate citations or strengthen conclusions.
"""

from __future__ import annotations

from typing import Any, Literal, Sequence

from pydantic import BaseModel, ConfigDict, Field


ContextItemType = Literal[
    "fact",
    "user_preference",
    "formal_decision",
    "pending_discussion",
    "goal",
    "progress",
    "todo",
    "open_issue",
]

ContextOpType = Literal[
    "ADD",
    "UPDATE",
    "SUPERSEDE",
    "ARCHIVE",
    "DELETE",
    "NO_OP",
]

AttachmentKind = Literal["image", "file", "audio"]
MAX_ATTACHMENTS_PER_TURN = 4


class AttachmentDescriptor(BaseModel):
    """Reserved multimodal attachment metadata protocol (no binary/vision processing in PR #4A)."""

    model_config = ConfigDict(extra="forbid")

    kind: AttachmentKind = Field(description="附件模态分类（image / file / audio）")
    name: str = Field(min_length=1, max_length=120, description="展示用文件名")
    mime_type: str = Field(min_length=3, max_length=80, description="标准 MIME 类型，如 image/jpeg")
    size_bytes: int = Field(
        ge=0,
        le=20 * 1024 * 1024,
        description="附件字节大小声明（上限 20MB）",
    )
    attachment_ref: str = Field(
        default="",
        max_length=160,
        description="预留对象引用标识（PR #4A 不接入视觉模型、不存储二进制载荷）",
    )


def validate_attachments_payload(raw_attachments: object) -> list[dict[str, Any]]:
    """Validate optional multimodal attachment metadata descriptors (max 4 items)."""
    if raw_attachments is None:
        return []
    if not isinstance(raw_attachments, list):
        raise ValueError("attachments must be a JSON array when provided")
    if len(raw_attachments) > MAX_ATTACHMENTS_PER_TURN:
        raise ValueError(f"attachments exceeds maximum count of {MAX_ATTACHMENTS_PER_TURN}")
    validated: list[dict[str, Any]] = []
    for item in raw_attachments:
        if not isinstance(item, dict):
            raise ValueError("each attachment entry must be a JSON object")
        desc = AttachmentDescriptor.model_validate(item)
        validated.append(desc.model_dump())
    return validated


class ContextMutationProposal(BaseModel):
    """Incremental ChatContext mutation proposed by Observer Agent and audited by Django."""

    op: ContextOpType = Field(description="增量动作：ADD / UPDATE / SUPERSEDE / ARCHIVE / DELETE / NO_OP")
    target_item_id: str = Field(
        default="",
        max_length=64,
        description="当 op 为 UPDATE / SUPERSEDE / ARCHIVE / DELETE 时必填的目标 item_id",
    )
    item_type: ContextItemType | None = Field(
        default=None,
        description="当 op 为 ADD / UPDATE / SUPERSEDE 时填写原子上下文类型",
    )
    content: str = Field(
        default="",
        max_length=500,
        description="简洁客观的单条上下文陈述（不得把待讨论观点写成正式决定）",
    )
    reason: str = Field(
        default="",
        max_length=300,
        description="本条提案的简要依据说明",
    )


class ObserverOutput(BaseModel):
    """Structured output returned by Observer Graph for one observed ChatTurn."""

    proposals: list[ContextMutationProposal] = Field(
        default_factory=list,
        description="针对当前 ChatSession 上下文条目的增量更新提案；若无值得持久化的新信息可返回空列表或 NO_OP",
    )


TendencyLevel = Literal[
    "倾向性相对明确",
    "存在一定倾向，但依据有限",
    "暂不能形成可靠倾向",
]

ConvergenceMode = Literal[
    "正常收束",
    "有限收束",
    "用户主动停止",
]

ConvergenceDecision = Literal[
    "need_more_inquiry",
    "limited_convergence",
    "normal_convergence",
]

NO_VERIFIED_SOURCES_LIMITATION = (
    "本次会话未实际查阅到本地已核验专业文献或共享知识条目，缺乏直接专业出处支撑。"
)


class InquiryDimensionItem(BaseModel):
    """Single covered inquiry dimension from the Ten Questions framework."""

    dimension: str = Field(
        description="问诊维度，如寒热、汗出、头身、饮食、胸腹、二便、听觉、口渴、睡眠、情志"
    )
    result: str = Field(
        description="实际采集结果，须明确区分明确否认、未询问、未注意、未选择或无法确认"
    )


class FourDiagnosticsRecord(BaseModel):
    """Explicit acquisition status for the four TCM diagnostic methods (望闻问切)."""

    inspection: str = Field(
        description="望诊实际取得情况；线上未实际望诊须明确标注未取得，用户转述/附件须标注来源"
    )
    auscultation_olfaction: str = Field(
        description="闻诊实际取得情况；线上未取得须明确标注"
    )
    inquiry: str = Field(
        description="问诊实际取得情况与信息来源"
    )
    palpation: str = Field(
        description="切诊实际取得情况；线上无法切脉及腹诊按压须明确标注未取得"
    )


class SyndromeCandidate(BaseModel):
    """Candidate TCM syndrome direction with paired positive and negative evidence."""

    name: str = Field(description="可能的证候方向（仅作倾向参考，不表述为临床确诊）")
    tendency_level: TendencyLevel = Field(description="与实际证据相匹配的倾向程度三档之一")
    supporting_evidence: list[str] = Field(
        default_factory=list,
        description="实际采集到的主要支持依据及相互印证情况",
    )
    counter_evidence: list[str] = Field(
        default_factory=list,
        description="与该方向不一致或尚无法解释的反向证据",
    )


class ConvergenceAssessment(BaseModel):
    """Independent Stage 3 convergence output per skills/inquire-tree/references/diagnosis-method.md."""

    decision: ConvergenceDecision = Field(
        description=(
            "信息充分性决策：need_more_inquiry（存在重要且可取得缺口需返回动态问诊）、"
            "limited_convergence（关键资料线上不可取得或矛盾未解，有限收束）、"
            "normal_convergence（信息已足以形成有依据倾向分析，正常收束）"
        )
    )
    convergence_mode: ConvergenceMode = Field(
        description="收束情况：正常收束、有限收束或用户主动停止"
    )
    follow_up_gaps: list[str] = Field(
        default_factory=list,
        description="当 decision 为 need_more_inquiry 时，列出仍可向用户核实的关键信息缺口",
    )
    suggested_follow_up_question: str = Field(
        default="",
        description="当需要返回动态问诊时，针对具体缺口的简洁中立补充问句",
    )
    key_facts: list[str] = Field(
        default_factory=list,
        description="整合本次完整问诊后确认的关键事实（保留时间与来源，不重复计分）",
    )
    unresolved_contradictions: list[str] = Field(
        default_factory=list,
        description="尚未澄清的矛盾陈述（如实分别保留，不自行选定单一说法）",
    )
    pending_items: list[str] = Field(
        default_factory=list,
        description="尚未取得的重要信息及其对判断的影响",
    )
    comprehensive_analysis: str = Field(
        description="1. 综合分析：结合主诉、病程与各表现之间的联系进行整体概括"
    )
    candidate_directions: list[SyndromeCandidate] = Field(
        default_factory=list,
        description="2–4. 可能的证候方向及其倾向程度、支持依据与反向证据",
    )
    professional_references: list[str] = Field(
        default_factory=list,
        description="5. 仅列出本会话工具实际查阅并采信的专业依据；未查阅时必须返回空列表 []",
    )
    limitations: list[str] = Field(
        default_factory=list,
        description="6. 判断局限（关键资料缺失、未解决矛盾、线上四诊局限及证据不足说明）",
    )
    tendency_conclusion: str = Field(
        description="7. 最终倾向性结论（不表述为临床确诊；证据不足时说明暂不能形成可靠倾向的原因）"
    )


class ReportNarrativeFields(BaseModel):
    """Stage 4 ReportAgent output limited strictly to user-facing factual record fields (Modules 1–5).

    Stage 4 MUST NOT produce or rewrite Module 6 convergence mode or Module 7 syndrome analysis;
    those are inherited verbatim from the validated, evidence-grounded Stage 3 ConvergenceAssessment.
    """

    is_simulated: bool = Field(default=True, description="是否为模拟问诊体验")
    chief_complaint: str = Field(description="一、主诉（主要不适及持续时间）")
    present_illness: str = Field(
        description="二、现病史（起病时间、症状特征、演变、诱因、伴随表现及加重缓解因素）"
    )
    inquiry_highlights: list[InquiryDimensionItem] = Field(
        default_factory=list,
        description="三、问诊要录（仅保留本次相关维度）",
    )
    relevant_history: str = Field(
        description="四、相关病史（既往史、用药与检查记录，保留来源与时间；未提及须明示）"
    )
    four_diagnostics: FourDiagnosticsRecord = Field(description="五、四诊采集情况")
    safety_notice: str = Field(
        default=(
            "本报告包含基于用户自述及已取得资料形成的中医辨证倾向分析，"
            "仅供健康信息参考，不构成临床诊断或医疗意见；如症状持续加重或出现报警征象，请及时线下就医。"
        )
    )


class SyndromeAnalysisSection(BaseModel):
    """Module 7 of ConsultationReport, assembled directly from grounded Stage 3 assessment."""

    comprehensive_analysis: str = Field(description="1. 综合分析")
    candidate_directions: list[SyndromeCandidate] = Field(
        default_factory=list,
        description="2–4. 可能的证候方向及支持/反向证据",
    )
    professional_references: list[str] = Field(
        default_factory=list,
        description="5. 实际查阅的专业依据（每条均可回查至本会话已取得的证据）",
    )
    limitations: list[str] = Field(
        default_factory=list,
        description="6. 判断局限",
    )
    tendency_conclusion: str = Field(description="7. 倾向性结论")


def _extract_source_title(label: str) -> str:
    clean = (label or "").strip()
    if "（" in clean:
        clean = clean.split("（", 1)[0].strip()
    if "(" in clean:
        clean = clean.split("(", 1)[0].strip()
    return clean


def ground_convergence_assessment(
    assessment: ConvergenceAssessment,
    retrieved_citations: Sequence[str],
) -> ConvergenceAssessment:
    """Enforce evidence-grounding on Stage 3 output before persisting or assembling a report.

    Invariants:
    1. Every reference in `professional_references` MUST trace back to an actually retrieved
       source in `retrieved_citations`; unconsulted / fabricated references are stripped.
    2. When zero professional references were actually retrieved in the session,
       `professional_references` is forced to `[]`, an explicit lack-of-reference limitation is
       recorded, and no candidate may claim `倾向性相对明确`.
    """
    canonical_retrieved = [c.strip() for c in retrieved_citations if c and c.strip()]
    retrieved_by_exact = {c: c for c in canonical_retrieved}
    retrieved_titles: list[tuple[str, str]] = [
        (_extract_source_title(c), c) for c in canonical_retrieved if _extract_source_title(c)
    ]

    grounded_refs: list[str] = []
    if canonical_retrieved:
        for ref in assessment.professional_references:
            candidate = (ref or "").strip()
            if not candidate:
                continue
            matched: str | None = None
            if candidate in retrieved_by_exact:
                matched = retrieved_by_exact[candidate]
            else:
                ref_title = _extract_source_title(candidate)
                for src_title, canonical in retrieved_titles:
                    if ref_title and (ref_title == src_title or src_title in candidate or candidate in canonical):
                        matched = canonical
                        break
            if matched and matched not in grounded_refs:
                grounded_refs.append(matched)

    limitations = list(assessment.limitations)
    candidates = list(assessment.candidate_directions)

    if not canonical_retrieved:
        grounded_refs = []
        if not any("未实际查阅" in item or "缺乏直接专业出处" in item for item in limitations):
            limitations.append(NO_VERIFIED_SOURCES_LIMITATION)
        # Per diagnosis-method.md §6, "倾向性相对明确" requires verified professional evidence.
        candidates = [
            cand.model_copy(update={"tendency_level": "存在一定倾向，但依据有限"})
            if cand.tendency_level == "倾向性相对明确"
            else cand
            for cand in candidates
        ]

    return assessment.model_copy(
        update={
            "professional_references": grounded_refs,
            "limitations": limitations,
            "candidate_directions": candidates,
        }
    )


class ConsultationReport(BaseModel):
    """Structured Stage 4 seven-module TCM consultation report per report-template.md."""

    is_simulated: bool = Field(default=True, description="是否为模拟问诊体验")
    chief_complaint: str = Field(description="一、主诉（主要不适及持续时间）")
    present_illness: str = Field(
        description="二、现病史（起病时间、症状特征、演变、诱因、伴随表现及加重缓解因素）"
    )
    inquiry_highlights: list[InquiryDimensionItem] = Field(
        default_factory=list,
        description="三、问诊要录（仅保留本次相关维度）",
    )
    relevant_history: str = Field(
        description="四、相关病史（既往史、用药与检查记录，保留来源与时间；未提及须明示）"
    )
    four_diagnostics: FourDiagnosticsRecord = Field(description="五、四诊采集情况")
    key_facts: list[str] = Field(default_factory=list, description="六、问诊小结 - 关键事实")
    pending_items: list[str] = Field(default_factory=list, description="六、问诊小结 - 待核实事项")
    convergence_mode: ConvergenceMode = Field(description="六、问诊小结 - 收束情况")
    syndrome_analysis: SyndromeAnalysisSection = Field(description="七、中医辨证倾向分析")
    safety_notice: str = Field(
        default=(
            "本报告包含基于用户自述及已取得资料形成的中医辨证倾向分析，"
            "仅供健康信息参考，不构成临床诊断或医疗意见；如症状持续加重或出现报警征象，请及时线下就医。"
        )
    )

    @classmethod
    def assemble_from_stage3(
        cls,
        *,
        assessment: ConvergenceAssessment,
        narrative: ReportNarrativeFields,
    ) -> "ConsultationReport":
        """Deterministically merge Stage 4 factual record fields with grounded Stage 3 analysis."""
        return cls(
            is_simulated=narrative.is_simulated,
            chief_complaint=narrative.chief_complaint,
            present_illness=narrative.present_illness,
            inquiry_highlights=list(narrative.inquiry_highlights),
            relevant_history=narrative.relevant_history,
            four_diagnostics=narrative.four_diagnostics,
            key_facts=list(assessment.key_facts),
            pending_items=list(assessment.pending_items),
            convergence_mode=assessment.convergence_mode,
            syndrome_analysis=SyndromeAnalysisSection(
                comprehensive_analysis=assessment.comprehensive_analysis,
                candidate_directions=list(assessment.candidate_directions),
                professional_references=list(assessment.professional_references),
                limitations=list(assessment.limitations),
                tendency_conclusion=assessment.tendency_conclusion,
            ),
            safety_notice=narrative.safety_notice,
        )

    def to_markdown(self) -> str:
        """Render the validated report strictly following report-template.md."""
        lines: list[str] = ["# 中医问诊报告 · Inquire Tree"]
        if self.is_simulated:
            lines.append("\n> 模拟体验")

        lines.extend(["", "## 一、主诉", "", self.chief_complaint])
        lines.extend(["", "## 二、现病史", "", self.present_illness])

        lines.extend(["", "## 三、问诊要录", ""])
        if self.inquiry_highlights:
            lines.extend(["| 问诊维度 | 采集结果 |", "|---|---|"])
            for item in self.inquiry_highlights:
                lines.append(f"| {item.dimension} | {item.result} |")
        else:
            lines.append("本次未采集到额外分维度问诊要录。")

        lines.extend(["", "## 四、相关病史", "", self.relevant_history])
        lines.extend(
            [
                "",
                "## 五、四诊采集情况",
                "",
                "| 四诊 | 实际取得的资料 |",
                "|---|---|",
                f"| 望诊 | {self.four_diagnostics.inspection} |",
                f"| 闻诊 | {self.four_diagnostics.auscultation_olfaction} |",
                f"| 问诊 | {self.four_diagnostics.inquiry} |",
                f"| 切诊 | {self.four_diagnostics.palpation} |",
            ]
        )

        facts_txt = "；".join(self.key_facts) if self.key_facts else "暂无充分已核实事实"
        pending_txt = "；".join(self.pending_items) if self.pending_items else "无"
        lines.extend(
            [
                "",
                "## 六、问诊小结",
                "",
                f"- 关键事实：{facts_txt}",
                f"- 待核实事项：{pending_txt}",
                f"- 收束情况：{self.convergence_mode}",
            ]
        )

        sa = self.syndrome_analysis
        lines.extend(
            [
                "",
                "## 七、中医辨证倾向分析",
                "",
                "### 1. 综合分析",
                "",
                sa.comprehensive_analysis,
                "",
                "### 2. 可能的证候方向",
                "",
            ]
        )
        if sa.candidate_directions:
            for cand in sa.candidate_directions:
                lines.append(f"- **{cand.name}**（{cand.tendency_level}）")
        else:
            lines.append("- 当前依据不足，暂不列出单一倾向证候方向。")

        lines.extend(["", "### 3. 支持依据", ""])
        support_lines = [
            f"- {cand.name}：{'；'.join(cand.supporting_evidence)}"
            for cand in sa.candidate_directions
            if cand.supporting_evidence
        ]
        lines.extend(support_lines or ["- 暂无充分支持依据。"])

        lines.extend(["", "### 4. 反向证据", ""])
        counter_lines = [
            f"- {cand.name}：{'；'.join(cand.counter_evidence)}"
            for cand in sa.candidate_directions
            if cand.counter_evidence
        ]
        lines.extend(counter_lines or ["- 暂未发现明确反向证据或相关线索尚未核实。"])

        lines.extend(["", "### 5. 专业依据", ""])
        lines.extend([f"- {ref}" for ref in sa.professional_references] or ["- 未取得足够直接专业文献支撑。"])

        lines.extend(["", "### 6. 判断局限", ""])
        lines.extend([f"- {lim}" for lim in sa.limitations] or ["- 线上无法完成望、闻、切诊及线下检查。"])

        lines.extend(["", "### 7. 倾向性结论", "", sa.tendency_conclusion, "", "---", "", self.safety_notice])
        return "\n".join(lines)
