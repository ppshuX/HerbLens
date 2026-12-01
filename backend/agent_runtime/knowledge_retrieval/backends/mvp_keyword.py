"""MVP lightweight file/keyword retrieval backend over Curated Markdown + Django ORM.

Key guarantees:
- Strictly enforces tiered indexing: draft, pending_review, deprecated, and not_indexed
  entries are excluded from default search results.
- Prioritizes high-value curated entries (priority_indexed) over standard indexed entries.
- Uses pure-Python Chinese n-gram + alphanumeric tokenization with domain-term gating so
  out-of-domain queries (e.g., 不寐/失眠) cleanly return empty hits instead of false matches.
"""

from __future__ import annotations

import re
from typing import Any, Sequence

from django.db.models import Q

from agent_runtime.knowledge_retrieval.backends.base import RetrievalBackend
from agent_runtime.knowledge_retrieval.types import KnowledgeHit, RetrievalResult, SourceRef
from knowledge.models import KnowledgeEntry, Topic
from knowledge.services.curated import load_entry_markdown

HAN_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
ASCII_TOKEN_RE = re.compile(r"[a-z0-9][a-z0-9_.-]*")

# Conversational stop phrases removed before extracting Han n-grams.
STOP_PHRASES = (
    "怎么鉴别",
    "如何鉴别",
    "有什么区别",
    "怎么区分",
    "如何区分",
    "需要注意什么",
    "有哪些",
    "是什么",
    "怎么样",
    "属于哪种",
    "请问",
    "帮我",
    "一下",
    "什么",
    "怎么",
    "如何",
    "哪些",
    "是否",
    "可以",
    "需要",
    "应该",
    "患者",
    "最近",
    "感觉",
    "出现",
    "伴随",
    "以及",
    "或者",
    "还是",
    "属于",
    "关于",
    "相关",
)

STOP_CHARS = set("的了和与或是这那在有吗呢啊呀吧嘛就也都而及被把对给向从到以于为")

# Generic TCM inquiry/consultation words that should boost ranking when paired with
# domain terms, but must NOT trigger a match by themselves on an unrelated complaint.
GENERIC_TCM_TERMS = {
    "中医",
    "辨证",
    "证候",
    "证型",
    "鉴别",
    "区别",
    "区分",
    "症状",
    "主症",
    "次症",
    "舌脉",
    "舌象",
    "脉象",
    "问诊",
    "特点",
    "特征",
    "表现",
    "依据",
    "资料",
    "标准",
    "规范",
    "共识",
    "指南",
    "原文",
    "定义",
    "病名",
    "分型",
    "治疗",
    "诊断",
    "分析",
    "报告",
    "倾向",
    "方向",
    "常见",
    "主要",
    "参考",
    "情况",
    "临床",
    "注意",
    "安全",
    "边界",
    "版本",
    "差异",
}

ELIGIBLE_REVIEW_STATUSES = (
    KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED,
    KnowledgeEntry.ReviewStatus.EXPERT_REVIEWED,
)
ELIGIBLE_INDEX_STATUSES = (
    KnowledgeEntry.IndexStatus.PRIORITY_INDEXED,
    KnowledgeEntry.IndexStatus.INDEXED,
)


def extract_query_terms(query: str) -> tuple[list[str], list[str]]:
    """Return (domain_terms, generic_terms) extracted from mixed Chinese/English query."""
    cleaned = query.strip().lower()
    if not cleaned:
        return [], []

    for phrase in STOP_PHRASES:
        cleaned = cleaned.replace(phrase, " ")

    domain_terms: list[str] = []
    generic_terms: list[str] = []
    seen: set[str] = set()

    def _add(term: str) -> None:
        if not term or term in seen:
            return
        seen.add(term)
        if term in GENERIC_TCM_TERMS:
            generic_terms.append(term)
        else:
            domain_terms.append(term)

    for tok in ASCII_TOKEN_RE.findall(cleaned):
        if len(tok) >= 2:
            _add(tok)

    for run in HAN_RUN_RE.findall(cleaned):
        # Split Han run on stop characters into clean content segments.
        segments = [seg for seg in re.split(f"[{''.join(STOP_CHARS)}]+", run) if seg]
        for seg in segments:
            if len(seg) < 2:
                continue
            if len(seg) <= 6:
                _add(seg)
            # Extract 2-grams and 4-grams so compound TCM terms match reliably.
            for n in (4, 3, 2):
                if len(seg) >= n:
                    for idx in range(len(seg) - n + 1):
                        _add(seg[idx : idx + n])

    return domain_terms, generic_terms


def build_source_refs(entry: KnowledgeEntry) -> list[SourceRef]:
    refs: list[SourceRef] = []
    for link in entry.source_links.select_related("document").all():
        doc = link.document
        refs.append(
            SourceRef(
                doc_id=doc.doc_id,
                title=doc.title,
                authors_or_org=doc.authors_or_org,
                edition_or_version=doc.edition_or_version,
                standard_or_doi=doc.standard_or_doi,
                official_url=doc.official_url,
                section=link.section,
                page_range=link.page_range,
                locator_note=link.locator_note,
                evidence_role=link.evidence_role,
                verification_status=doc.verification_status,
                license_status=doc.license_status,
                fulltext_status=doc.fulltext_status,
            )
        )
    return refs


def resolve_topic_filter_slugs(topics: Sequence[str] | None) -> list[str]:
    """Map user-provided topic slugs, Chinese names, or aliases to canonical Topic slugs."""
    if not topics:
        return []
    requested = [t.strip().lower() for t in topics if t and t.strip()]
    if not requested:
        return []

    matched_slugs: list[str] = []
    for topic in Topic.objects.all():
        candidates = {topic.slug.lower(), topic.name.lower()}
        candidates.update(str(a).lower() for a in (topic.aliases or []))
        if any(req in candidates for req in requested):
            matched_slugs.append(topic.slug)

    # Preserve unmatched raw tokens so filtering by an unknown topic cleanly yields 0 hits
    # instead of silently dropping the filter.
    if not matched_slugs:
        return requested
    return matched_slugs


def extract_relevant_excerpt(body: str, matched_terms: Sequence[str], max_chars: int = 360) -> str:
    """Pick the paragraph/section in Markdown with the highest matched-term density."""
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", body) if p.strip() and not p.strip().startswith("# ")]
    if not paragraphs:
        return body[:max_chars].strip()

    best_para = paragraphs[0]
    best_weight = -1.0
    for para in paragraphs:
        lower_para = para.lower()
        first_line = lower_para.splitlines()[0] if lower_para else ""
        weight = sum(
            (len(term) * (2.0 if term in first_line else 1.0))
            for term in matched_terms
            if term in lower_para
        )
        if weight > best_weight:
            best_weight = weight
            best_para = para

    if len(best_para) <= max_chars:
        return best_para
    return best_para[: max_chars - 1].rstrip() + "…"


class MvpKeywordBackend(RetrievalBackend):
    """Lightweight keyword + metadata retrieval over Curated Markdown entries."""

    name = "mvp_keyword"

    def search(
        self,
        query: str,
        *,
        topics: Sequence[str] | None = None,
        filters: dict[str, Any] | None = None,
        limit: int = 5,
    ) -> RetrievalResult:
        filters = filters or {}
        limit = max(1, min(int(limit), 20))

        # Tiered indexing gate: exclude unverified/draft/not_indexed by default.
        eligible_qs = KnowledgeEntry.objects.filter(
            review_status__in=ELIGIBLE_REVIEW_STATUSES,
            index_status__in=ELIGIBLE_INDEX_STATUSES,
        )
        qs = eligible_qs.prefetch_related("topics", "source_links__document").distinct()

        filtered_topic_slugs = resolve_topic_filter_slugs(topics)
        if filtered_topic_slugs:
            qs = qs.filter(topics__slug__in=filtered_topic_slugs)

        if filters.get("entry_type"):
            qs = qs.filter(entry_type=filters["entry_type"])
        if filters.get("review_status"):
            qs = qs.filter(review_status=filters["review_status"])
        if filters.get("doc_id"):
            qs = qs.filter(source_links__document__doc_id=filters["doc_id"])

        candidates = list(qs)
        domain_terms, generic_terms = extract_query_terms(query)

        # Diagnostics for quality tooling: which eligible entries the filters removed, and the
        # score and outcome of every candidate (hit, cut by limit, or gated with a reason).
        filters_applied = bool(
            filtered_topic_slugs or filters.get("entry_type") or filters.get("review_status") or filters.get("doc_id")
        )
        excluded_by_filters: list[str] = []
        if filters_applied:
            candidate_ids = {entry.entry_id for entry in candidates}
            excluded_by_filters = sorted(
                set(eligible_qs.values_list("entry_id", flat=True)) - candidate_ids
            )
        candidate_records: list[dict[str, Any]] = []
        passed_records: dict[str, dict[str, Any]] = {}
        diagnostics: dict[str, Any] = {
            "domain_terms": domain_terms,
            "generic_terms": generic_terms,
            "excluded_by_filters": excluded_by_filters,
            "candidates": candidate_records,
        }

        if not candidates:
            return RetrievalResult(
                query=query,
                hits=[],
                total_candidates_checked=0,
                filtered_topics=filtered_topic_slugs,
                backend_name=self.name,
                sufficient_local_hits=False,
                empty_reason="本地共享知识库中暂无符合主题或过滤条件的已核验条目。",
                diagnostics=diagnostics,
            )

        scored_hits: list[KnowledgeHit] = []
        raw_query_lower = query.strip().lower()

        for entry in candidates:
            try:
                md_doc = load_entry_markdown(entry)
            except FileNotFoundError:
                candidate_records.append(
                    {"knowledge_id": entry.entry_id, "score": None, "outcome": "missing_file", "matched_terms": []}
                )
                continue

            topic_slugs = [t.slug for t in entry.topics.all()]
            topic_blob = " ".join(
                [t.slug + " " + t.name + " " + " ".join(str(a) for a in (t.aliases or [])) for t in entry.topics.all()]
            ).lower()
            title_lower = entry.title.lower()
            summary_lower = entry.summary.lower()
            body_lower = md_doc.body.lower()

            matched_domain: list[str] = []
            matched_generic: list[str] = []
            matched_in_metadata = False
            matched_long_domain = False
            score = 0.0

            if raw_query_lower and len(raw_query_lower) >= 2:
                if raw_query_lower in title_lower:
                    score += 12.0
                    matched_in_metadata = True
                elif raw_query_lower in summary_lower:
                    score += 8.0
                    matched_in_metadata = True
                elif raw_query_lower in body_lower:
                    score += 5.0

            for term in domain_terms:
                term_weight = 1.6 if len(term) >= 4 else (1.25 if len(term) == 3 else 1.0)
                hit_here = False
                if term in title_lower:
                    score += 4.5 * term_weight
                    hit_here = True
                    matched_in_metadata = True
                if term in topic_blob:
                    score += 3.5 * term_weight
                    hit_here = True
                    matched_in_metadata = True
                if term in summary_lower:
                    score += 2.5 * term_weight
                    hit_here = True
                    matched_in_metadata = True
                if term in body_lower:
                    score += 1.5 * term_weight
                    hit_here = True
                if hit_here:
                    matched_domain.append(term)
                    if len(term) >= 3:
                        matched_long_domain = True

            for term in generic_terms:
                if term in title_lower:
                    score += 1.2
                    matched_generic.append(term)
                elif term in summary_lower or term in body_lower:
                    score += 0.4
                    matched_generic.append(term)

            matched_all = matched_domain + matched_generic
            record: dict[str, Any] = {
                "knowledge_id": entry.entry_id,
                "score": round(score, 3),
                "outcome": "",
                "matched_terms": matched_all,
            }
            candidate_records.append(record)

            # Domain-term + relevance gating prevents unrelated complaints (e.g. 不寐/入睡困难)
            # from false-matching 痞满 entries via a single stray generic 2-gram (e.g. "困难" in "吞咽困难").
            if domain_terms and not matched_domain:
                record["outcome"] = "gated_no_domain_match"
                continue
            if domain_terms and not filtered_topic_slugs:
                domain_coverage = len(matched_domain) / max(1, len(domain_terms))
                strong_body_match = matched_long_domain and score >= 4.0
                if not matched_in_metadata and not strong_body_match and domain_coverage < 0.25:
                    record["outcome"] = "gated_low_relevance"
                    continue
            if not domain_terms and not generic_terms and not filtered_topic_slugs:
                record["outcome"] = "gated_no_terms"
                continue
            if not domain_terms and not matched_generic and not filtered_topic_slugs:
                record["outcome"] = "gated_no_match"
                continue

            # Tiered indexing boost: high-value curated entries rank ahead of standard indexed ones.
            if entry.index_status == KnowledgeEntry.IndexStatus.PRIORITY_INDEXED:
                score += 1.5
            if entry.review_status == KnowledgeEntry.ReviewStatus.EXPERT_REVIEWED:
                score += 1.0
            if filtered_topic_slugs and score == 0.0:
                score = 1.0
            record["score"] = round(score, 3)
            passed_records[entry.entry_id] = record

            excerpt = extract_relevant_excerpt(md_doc.body, matched_all)

            scored_hits.append(
                KnowledgeHit(
                    knowledge_id=entry.entry_id,
                    title=entry.title,
                    entry_type=entry.entry_type,
                    topics=topic_slugs,
                    excerpt=excerpt,
                    content=md_doc.body,
                    version=entry.version,
                    review_status=entry.review_status,
                    clinical_review_note=entry.clinical_review_note,
                    index_status=entry.index_status,
                    markdown_path=entry.markdown_path,
                    sources=build_source_refs(entry),
                    internal_score=round(score, 3),
                )
            )

        scored_hits.sort(key=lambda h: (-h.internal_score, h.knowledge_id))
        top_hits = scored_hits[:limit]
        for rank, hit in enumerate(scored_hits, start=1):
            passed = passed_records[hit.knowledge_id]
            passed["rank"] = rank
            passed["outcome"] = "hit" if rank <= limit else "cut_by_limit"

        if not top_hits:
            return RetrievalResult(
                query=query,
                hits=[],
                total_candidates_checked=len(candidates),
                filtered_topics=filtered_topic_slugs,
                backend_name=self.name,
                sufficient_local_hits=False,
                empty_reason="本地共享知识库中未检索到与当前专业问题匹配的已核验知识条目，需按 sources.md 规则评估外部权威查证或如实说明局限。",
                diagnostics=diagnostics,
            )

        return RetrievalResult(
            query=query,
            hits=top_hits,
            total_candidates_checked=len(candidates),
            filtered_topics=filtered_topic_slugs,
            backend_name=self.name,
            sufficient_local_hits=True,
            empty_reason="",
            diagnostics=diagnostics,
        )
