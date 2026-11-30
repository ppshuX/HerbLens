"""Idempotent management command to seed the verified 痞满 pilot Knowledge assets.

Only verified official consensus/standard metadata and source-verified curated Markdown
entries enter default retrieval; unverified/reprint documents (such as the 2018 guideline
without original journal verification) are explicitly stored with index_status='stored_only'
to exercise tiered indexing governance.
"""

from __future__ import annotations

from django.core.management.base import BaseCommand

from knowledge.models import Document, KnowledgeEntry, KnowledgeSourceLink, Topic
from knowledge.services.curated import register_knowledge_entry
from knowledge.services.documents import register_document


PILOT_TOPICS = [
    {
        "slug": "piman",
        "name": "痞满",
        "aliases": ["胃痞", "胃痞病", "心下痞", "脘腹痞闷", "饭后胃胀", "餐后饱胀"],
        "description": "中医痞满病概念、安全边界、证候条目与鉴别依据试点主题。",
    },
    {
        "slug": "functional-dyspepsia",
        "name": "功能性消化不良",
        "aliases": ["FD", "PDS", "EPS", "餐后不适综合征", "上腹痛综合征"],
        "description": "功能性消化不良中西医结合/中医证候边界、复合兼证与报警征象分流。",
    },
    {
        "slug": "tcm-terminology",
        "name": "中医病证术语与代码",
        "aliases": ["国标", "分类与代码", "证候术语", "GB/T 15657", "GB/T 16751.2"],
        "description": "国家标准中医病证分类代码与证候术语定义参考（不替代病种诊断标准）。",
    },
]

PILOT_DOCUMENTS = [
    {
        "doc_id": "doc-piman-consensus-2023",
        "title": "痞满中医诊疗专家共识（2023）",
        "authors_or_org": "中华中医药学会脾胃病分会（田锋亮、李延萍、刘凤斌、杨小军等）",
        "doc_type": Document.DocType.CONSENSUS,
        "publication_year": 2024,
        "edition_or_version": "2024, 32(5):363-369",
        "standard_or_doi": "DOI:10.3969/j.issn.1671-038X.2024.05.01",
        "official_url": "https://www.whuhzzs.com/article/doi/10.3969/j.issn.1671-038X.2024.05.01",
        "fulltext_status": Document.FulltextStatus.OFFICIAL_EXTERNAL,
        "license_status": Document.LicenseStatus.PUBLIC_READ_UNCONFIRMED,
        "verification_status": Document.VerificationStatus.VERIFIED,
        "index_status": Document.IndexStatus.INDEXED,
        "topic_slugs": ["piman"],
        "notes": "官方期刊公开 HTML/PDF 已核对正文（§1.1、§2.2.2、§3.1–3.7，pp.364–365）；未见开放再许可，不打包 PDF 全文入 Git。",
    },
    {
        "doc_id": "doc-fd-caim-2025",
        "title": "功能性消化不良中西医结合诊疗专家共识",
        "authors_or_org": "中国中西医结合学会（李岩、王垂杰、李玉锋等）",
        "doc_type": Document.DocType.CONSENSUS,
        "publication_year": 2025,
        "edition_or_version": "T/CAIM 003—2025 / 期刊版 2025, 33(11):1004-1015",
        "standard_or_doi": "T/CAIM 003—2025; DOI:10.3969/j.issn.1671-038X.2025.11.03",
        "official_url": "https://www.whuhzzs.com/data/article/zxyxh/preview/pdf/zgzxyjhxhzz-33-11-1004.pdf",
        "fulltext_status": Document.FulltextStatus.OFFICIAL_EXTERNAL,
        "license_status": Document.LicenseStatus.PUBLIC_READ_UNCONFIRMED,
        "verification_status": Document.VerificationStatus.VERIFIED,
        "index_status": Document.IndexStatus.INDEXED,
        "topic_slugs": ["piman", "functional-dyspepsia"],
        "notes": "官方标准与期刊版全文已核对（§3.2.1 报警征象、§6.1–6.5 五证与复合兼证）；未打包原 PDF 入库。",
    },
    {
        "doc_id": "doc-fd-tcm-consensus-2023",
        "title": "功能性消化不良中医诊疗专家共识意见（2023）",
        "authors_or_org": "中华中医药学会脾胃病分会（张声生、唐旭东等）",
        "doc_type": Document.DocType.CONSENSUS,
        "publication_year": 2024,
        "edition_or_version": "2024, 39(3):1372-1378",
        "standard_or_doi": "中华中医药杂志 2024, 39(3):1372-1378",
        "official_url": "https://www.zhzyyzz.com/CN/Y2024/V39/I3/1372",
        "fulltext_status": Document.FulltextStatus.OFFICIAL_EXTERNAL,
        "license_status": Document.LicenseStatus.PUBLIC_READ_UNCONFIRMED,
        "verification_status": Document.VerificationStatus.VERIFIED,
        "index_status": Document.IndexStatus.INDEXED,
        "topic_slugs": ["piman", "functional-dyspepsia"],
        "notes": "用于 FD 亚型与中医病名边界及 S2/S3 版本对照（pp.1372–1373）；不作全文再分发。",
    },
    {
        "doc_id": "doc-gbt-15657-2021",
        "title": "GB/T 15657—2021 中医病证分类与代码",
        "authors_or_org": "国家市场监督管理总局、国家标准化管理委员会",
        "doc_type": Document.DocType.STANDARD,
        "publication_year": 2021,
        "edition_or_version": "2021-10-11 发布现行",
        "standard_or_doi": "GB/T 15657—2021",
        "official_url": "https://openstd.samr.gov.cn/bzgk/std/newGbInfo?hcno=41FD9D06E5BE4F84EA1D8D07101BED2C",
        "fulltext_status": Document.FulltextStatus.OFFICIAL_EXTERNAL,
        "license_status": Document.LicenseStatus.RESTRICTED,
        "verification_status": Document.VerificationStatus.VERIFIED,
        "index_status": Document.IndexStatus.DEFERRED_LICENSE,
        "topic_slugs": ["piman", "tcm-terminology"],
        "notes": "国家标准有版权声明，不入库全文且不进入全文索引；仅保留胃痞 A04.03.15 等代码映射出处。",
    },
    {
        "doc_id": "doc-gbt-16751-2-2021",
        "title": "GB/T 16751.2—2021 中医临床诊疗术语 第2部分：证候",
        "authors_or_org": "国家市场监督管理总局、国家标准化管理委员会",
        "doc_type": Document.DocType.STANDARD,
        "publication_year": 2021,
        "edition_or_version": "2021-11-26 发布现行",
        "standard_or_doi": "GB/T 16751.2—2021",
        "official_url": "https://openstd.samr.gov.cn/bzgk/gb/newGbInfo?hcno=C71A9DAD24CB1252F12439D1F045DA6A",
        "fulltext_status": Document.FulltextStatus.OFFICIAL_EXTERNAL,
        "license_status": Document.LicenseStatus.RESTRICTED,
        "verification_status": Document.VerificationStatus.VERIFIED,
        "index_status": Document.IndexStatus.DEFERRED_LICENSE,
        "topic_slugs": ["piman", "tcm-terminology"],
        "notes": "仅用于证候术语定义与类目属性边界核对；未见全文建库再分发许可，不批量复制正文。",
    },
    {
        "doc_id": "doc-piman-guideline-2018",
        "title": "痞满中医临床实践指南（2018）",
        "authors_or_org": "世界中医药学会联合会消化病专业委员会（唐旭东、王凤云、李慧臻等）",
        "doc_type": Document.DocType.GUIDELINE,
        "publication_year": 2019,
        "edition_or_version": "中医杂志 2019, 60(17):1520-1530",
        "standard_or_doi": "DOI:10.13288/j.11-2166/r.2019.17.019",
        "official_url": "https://publish.cnki.net/journal/portal/zzyz/client/paper/cec149ac73270d562f45aefef196c2fa",
        "fulltext_status": Document.FulltextStatus.PARTIAL_OFFICIAL,
        "license_status": Document.LicenseStatus.UNKNOWN,
        "verification_status": Document.VerificationStatus.UNVERIFIED,
        "index_status": Document.IndexStatus.STORED_ONLY,
        "topic_slugs": ["piman"],
        "notes": "仅取得官方元数据与摘要，完整条文（含胃阴不足证）来自转载尚未逐页核对原刊；按分级索引保存但不进入默认正式检索。",
    },
]

PILOT_ENTRIES = [
    {
        "entry_id": "kn-piman-overview-safety",
        "title": "痞满定义、病名适用边界与报警征象安全分流",
        "markdown_path": "knowledge/curated/piman/01-overview-and-safety.md",
        "entry_type": KnowledgeEntry.EntryType.SAFETY_BOUNDARY,
        "summary": "痞满核心定义、胃痞与胃痛/FD-PDS/EPS 病名边界及报警征象先安全分流规则。",
        "version": "1.0.0",
        "review_status": KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED,
        "clinical_review_note": "基于官方全文共识核对整理；待中医临床专家审阅，不构成临床诊断规则。",
        "index_status": KnowledgeEntry.IndexStatus.PRIORITY_INDEXED,
        "topic_slugs": ["piman", "functional-dyspepsia"],
        "source_links": [
            {
                "doc_id": "doc-piman-consensus-2023",
                "section": "§1.1, §2.2.2",
                "page_range": "p.364",
                "locator_note": "痞满定义与虚实夹杂动态病机",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.PRIMARY_SOURCE,
            },
            {
                "doc_id": "doc-fd-caim-2025",
                "section": "§3.2.1, §4.2.1, §4.2.3, §5",
                "page_range": "pp.1005–1006",
                "locator_note": "报警征象、无警报不能排除器质性疾病及 GERD/IBS/Hp 重叠边界",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.PRIMARY_SOURCE,
            },
            {
                "doc_id": "doc-fd-tcm-consensus-2023",
                "section": "中医范畴与 PDS/EPS 对应",
                "page_range": "pp.1372–1373",
                "locator_note": "PDS 归胃痞、EPS 归胃痛及亚型重叠",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.CROSS_CHECK,
            },
            {
                "doc_id": "doc-gbt-15657-2021",
                "section": "表2 胃痞条目",
                "page_range": "A04.03.15",
                "locator_note": "胃痞病名代码参考",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.TERMINOLOGY_REF,
            },
        ],
    },
    {
        "entry_id": "kn-piman-s1-syndromes",
        "title": "痞满七个常见证候条目与组合条件（2023 专家共识）",
        "markdown_path": "knowledge/curated/piman/02-s1-seven-syndromes.md",
        "entry_type": KnowledgeEntry.EntryType.SYNDROME,
        "summary": "S1 共识 7 个常见证候（肝胃不和、胆胃郁热、痰湿内阻、脾胃湿热、饮食积滞、寒热错杂、脾胃虚弱（寒））主次症、舌脉及组合条件。",
        "version": "1.0.0",
        "review_status": KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED,
        "clinical_review_note": "逐项核对 S1 官方全文 §3.1–3.7；原代码末尾点保留待核；待中医临床专家审阅。",
        "index_status": KnowledgeEntry.IndexStatus.PRIORITY_INDEXED,
        "topic_slugs": ["piman"],
        "source_links": [
            {
                "doc_id": "doc-piman-consensus-2023",
                "section": "§3.1–§3.7 及组合条件",
                "page_range": "pp.364–365",
                "locator_note": "7 证主症、次症、舌脉、原文代码及“主症必备，加次症2项，参考舌脉”条件",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.PRIMARY_SOURCE,
            }
        ],
    },
    {
        "entry_id": "kn-piman-diff-pairs",
        "title": "痞满高混淆证候鉴别依据与反向证据语义（研究归纳）",
        "markdown_path": "knowledge/curated/piman/03-syndrome-differentiation-pairs.md",
        "entry_type": KnowledgeEntry.EntryType.DIFFERENTIATION,
        "summary": "痰湿内阻 vs 脾胃湿热、饮食积滞 vs 痰湿/湿热、肝胃不和 vs 胆胃郁热、脾胃虚弱（寒）vs 寒热错杂等高频混淆证候鉴别维度与反向证据语义。",
        "version": "1.0.0",
        "review_status": KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED,
        "clinical_review_note": "基于 S1/S2 原文整理的研究归纳，明确非新增诊断标准；待中医临床专家审核。",
        "index_status": KnowledgeEntry.IndexStatus.PRIORITY_INDEXED,
        "topic_slugs": ["piman", "functional-dyspepsia"],
        "source_links": [
            {
                "doc_id": "doc-piman-consensus-2023",
                "section": "§3.1–§3.7",
                "page_range": "pp.364–365",
                "locator_note": "S1 四组高混淆证候原文对比依据",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.RESEARCH_SYNTHESIS,
            },
            {
                "doc_id": "doc-fd-caim-2025",
                "section": "§6.1–§6.5",
                "page_range": "pp.1006–1007",
                "locator_note": "S2 FD 证候鉴别对比依据",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.RESEARCH_SYNTHESIS,
            },
        ],
    },
    {
        "entry_id": "kn-piman-fd-version-diff",
        "title": "功能性消化不良（FD）五证、复合兼证、版本差异与国标术语边界",
        "markdown_path": "knowledge/curated/piman/04-fd-s2-s3-boundaries-and-version-diff.md",
        "entry_type": KnowledgeEntry.EntryType.VERSION_DIFF,
        "summary": "S2 2025 FD 五证与复合兼证、S3 vs S2 寒热错杂/脾胃湿热实质版本差异及 GB/T 15657、GB/T 16751.2 使用边界。",
        "version": "1.0.0",
        "review_status": KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED,
        "clinical_review_note": "核对 S2/S3/S7/S13 官方全文整理；保留版本差异不混拼；待中医临床专家审阅。",
        "index_status": KnowledgeEntry.IndexStatus.INDEXED,
        "topic_slugs": ["piman", "functional-dyspepsia", "tcm-terminology"],
        "source_links": [
            {
                "doc_id": "doc-fd-caim-2025",
                "section": "§6.1–§6.5 及辨证说明",
                "page_range": "pp.1006–1007",
                "locator_note": "2025 中西医结合 FD 五证及复合证/兼证界定",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.PRIMARY_SOURCE,
            },
            {
                "doc_id": "doc-fd-tcm-consensus-2023",
                "section": "五证条目对照",
                "page_range": "p.1373",
                "locator_note": "2024 中医 FD 共识寒热错杂与脾胃湿热版本差异",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.CROSS_CHECK,
            },
            {
                "doc_id": "doc-gbt-16751-2-2021",
                "section": "范围及 3.10、6.3/6.6 条目",
                "page_range": "pp.1, 5, 122, 194–195, 201, 234–240",
                "locator_note": "证候术语定义与类目不直接用于临床诊断边界",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.TERMINOLOGY_REF,
            },
            {
                "doc_id": "doc-gbt-15657-2021",
                "section": "范围与编码规则",
                "page_range": "标准正文",
                "locator_note": "A/B/C 标识符与末尾点类目属性",
                "evidence_role": KnowledgeSourceLink.EvidenceRole.TERMINOLOGY_REF,
            },
        ],
    },
]


def seed_piman_pilot_data() -> dict[str, int]:
    """Idempotently register the verified 痞满 pilot topics, documents, and Markdown entries."""
    for topic_spec in PILOT_TOPICS:
        Topic.objects.update_or_create(
            slug=topic_spec["slug"],
            defaults={
                "name": topic_spec["name"],
                "aliases": topic_spec["aliases"],
                "description": topic_spec["description"],
            },
        )

    for doc_spec in PILOT_DOCUMENTS:
        register_document(**doc_spec)

    for entry_spec in PILOT_ENTRIES:
        register_knowledge_entry(**entry_spec)

    return {
        "topics": len(PILOT_TOPICS),
        "documents": len(PILOT_DOCUMENTS),
        "entries": len(PILOT_ENTRIES),
    }


class Command(BaseCommand):
    help = "Seed verified 痞满 pilot topics, document metadata, and curated Markdown entries."

    def handle(self, *args, **options) -> None:
        counts = seed_piman_pilot_data()
        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded 痞满 pilot knowledge: {counts['topics']} topics, "
                f"{counts['documents']} documents, {counts['entries']} curated entries."
            )
        )
