"""Shared Knowledge Retrieval toolset wrapping KnowledgeRetrievalService asynchronously.

Strict invariants:
- Always goes through KnowledgeRetrievalService (never bypasses ORM/permission/tiered-index gates).
- Uses sync_to_async so Django SQLite/ORM queries never block the ASGI event loop.
- Distinguishes search hit from evidence sufficiency (a hit is NOT automatically sufficient proof).
- Never transmits `authorized_local` document fulltext to remote LLM providers; remote models
  may only receive bibliographic metadata/notes (and `public_domain` fulltext when requested).
- Never leaks internal_score, BM25, backend_name, or candidate counts into user-facing outputs.
"""

from __future__ import annotations

import time

from asgiref.sync import sync_to_async
from pydantic_ai import FunctionToolset, RunContext

from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.retrieval_trace import record_document, record_knowledge, record_search


def _format_source_label(doc_id: str, title: str, version: str, section: str = "", pages: str = "") -> str:
    locator = " ".join(part for part in (section, pages) if part)
    return " · ".join(part for part in (title, version, locator, doc_id) if part)


def build_knowledge_toolset() -> FunctionToolset[HerbLensDeps]:
    """Create a FunctionToolset exposing HerbLens's unified KnowledgeRetrievalService."""
    toolset: FunctionToolset[HerbLensDeps] = FunctionToolset()

    @toolset.tool
    async def search_shared_knowledge(
        ctx: RunContext[HerbLensDeps],
        query: str,
        topics: list[str] | None = None,
        limit: int = 3,
    ) -> str:
        """Search HerbLens shared verified Knowledge for TCM syndrome, differentiation, or safety evidence.

        Use when professional evidence is needed (NOT when missing patient facts — ask the user first).
        Review the returned provenance, review status, and excerpt carefully; a search hit does NOT
        automatically prove sufficiency for the user's specific presentation.
        """
        clamped_limit = max(1, min(int(limit), 5))
        started = time.perf_counter()
        result = await sync_to_async(
            ctx.deps.retrieval_service.search_knowledge,
            thread_sensitive=True,
        )(query=query, topics=topics, limit=clamped_limit)
        latency_ms = (time.perf_counter() - started) * 1000
        citations_before = len(ctx.deps.citations_collected)

        ctx.deps.tool_audit_log.append(
            {
                "tool": "search_shared_knowledge",
                "query": query,
                "topics": list(topics or []),
                "hit_ids": [h.knowledge_id for h in result.hits],
                "sufficient_local_hits": result.sufficient_local_hits,
            }
        )

        if not result.hits:
            ctx.deps.evidence_records.append(
                {
                    "tool": "search_shared_knowledge",
                    "query": query,
                    "status": "local_empty",
                    "note": result.empty_reason,
                }
            )
            empty_text = (
                "LOCAL_KNOWLEDGE_INSUFFICIENT: 本地已核验知识库未命中足够直接的专业依据。\n"
                f"说明：{result.empty_reason or '当前主题尚未在本地共享知识库沉淀或检索条件未覆盖。'}\n"
                "处理要求：请区分缺失的是患者事实还是专业依据；若需进一步核实可参照 sources.md 外部权威入口，"
                "在未取得可靠原文前必须诚实保留不确定性，不得编造证候鉴别依据。"
            )
            record_search(
                ctx.deps,
                query=query,
                topics=topics,
                limit=clamped_limit,
                result=result,
                latency_ms=latency_ms,
                tool_return=empty_text,
                hit_labels=[],
                citations_added=[],
            )
            return empty_text

        blocks: list[str] = [
            "【本地共享知识检索工作材料（仅供内部专业判断，不得向用户暴露检索技术参数）】",
            "注意：命中条目不等于证据充分，请结合患者实际事实、核验状态与原文范围审慎对照。",
        ]
        hit_labels: list[list[str]] = []
        for hit in result.hits:
            source_items: list[str] = []
            labels: list[str] = []
            for src in hit.sources:
                label = _format_source_label(src.doc_id, src.title, src.edition_or_version, src.section, src.page_range)
                labels.append(label)
                ctx.deps.record_citation(label)
                source_items.append(
                    f"[{src.doc_id}] {label}（角色：{src.evidence_role or 'supporting'}）"
                )
            ctx.deps.evidence_records.append(
                {
                    "tool": "search_shared_knowledge",
                    "knowledge_id": hit.knowledge_id,
                    "title": hit.title,
                    "version": hit.version,
                    "review_status": hit.review_status,
                    "clinical_review_note": hit.clinical_review_note,
                    "sources": [s.doc_id for s in hit.sources],
                }
            )
            blocks.append(
                f"\n### 条目 {hit.knowledge_id}：{hit.title}\n"
                f"- 主题：{', '.join(hit.topics)} | 版本：{hit.version}\n"
                f"- 审核状态：{hit.review_status}"
                + (f"（说明：{hit.clinical_review_note}）" if hit.clinical_review_note else "")
                + f"\n- 来源定位：{'; '.join(source_items) if source_items else '无已登记出处'}\n"
                f"- 摘要与片段：\n{hit.excerpt}\n"
                f"（如需核对完整条文，可调用 get_knowledge('{hit.knowledge_id}') 或 get_source_document(doc_id)）"
            )
            hit_labels.append(labels)

        text = "\n".join(blocks)
        record_search(
            ctx.deps,
            query=query,
            topics=topics,
            limit=clamped_limit,
            result=result,
            latency_ms=latency_ms,
            tool_return=text,
            hit_labels=hit_labels,
            citations_added=ctx.deps.citations_collected[citations_before:],
        )
        return text

    @toolset.tool
    async def get_knowledge(ctx: RunContext[HerbLensDeps], knowledge_id: str) -> str:
        """Fetch full verified curated Markdown body and provenance links by knowledge_id."""
        started = time.perf_counter()
        detail = await sync_to_async(
            ctx.deps.retrieval_service.get_knowledge,
            thread_sensitive=True,
        )(knowledge_id, include_unverified=False)
        latency_ms = (time.perf_counter() - started) * 1000
        citations_before = len(ctx.deps.citations_collected)

        ctx.deps.tool_audit_log.append(
            {
                "tool": "get_knowledge",
                "knowledge_id": knowledge_id,
                "found": detail is not None,
            }
        )

        if detail is None:
            missing_text = (
                f"KNOWLEDGE_NOT_AVAILABLE: 未找到可进入正式检索范围的知识条目 {knowledge_id!r}"
                "（可能不存在、尚未核验或被权限/分级索引隔离）。"
            )
            record_knowledge(
                ctx.deps,
                knowledge_id=knowledge_id,
                detail=None,
                labels=[],
                latency_ms=latency_ms,
                tool_return=missing_text,
                citations_added=[],
            )
            return missing_text

        source_lines: list[str] = []
        labels: list[str] = []
        for src in detail.sources:
            label = _format_source_label(src.doc_id, src.title, src.edition_or_version, src.section, src.page_range)
            labels.append(label)
            ctx.deps.record_citation(label)
            source_lines.append(
                f"- {src.doc_id}: {label}"
                + (f" | 备注：{src.locator_note}" if src.locator_note else "")
            )

        ctx.deps.evidence_records.append(
            {
                "tool": "get_knowledge",
                "knowledge_id": detail.knowledge_id,
                "title": detail.title,
                "version": detail.version,
                "review_status": detail.review_status,
                "clinical_review_note": detail.clinical_review_note,
                "sources": [s.doc_id for s in detail.sources],
            }
        )

        text = (
            f"# [{detail.knowledge_id}] {detail.title}\n"
            f"- 类型：{detail.entry_type} | 版本：{detail.version} | 主题：{', '.join(detail.topics)}\n"
            f"- 审核状态：{detail.review_status}"
            + (f"（{detail.clinical_review_note}）" if detail.clinical_review_note else "")
            + "\n- 关联原始文献：\n"
            + ("\n".join(source_lines) if source_lines else "- 无已登记文献")
            + f"\n\n## 正文\n{detail.content}"
        )
        record_knowledge(
            ctx.deps,
            knowledge_id=knowledge_id,
            detail=detail,
            labels=labels,
            latency_ms=latency_ms,
            tool_return=text,
            citations_added=ctx.deps.citations_collected[citations_before:],
        )
        return text

    @toolset.tool
    async def get_source_document(
        ctx: RunContext[HerbLensDeps],
        document_id: str,
        load_local_text: bool = False,
    ) -> str:
        """Inspect original Document metadata, edition, DOI/URL, verification & license status.

        Outbound fulltext policy:
        - `public_domain`: local text may be returned when requested.
        - `authorized_local`: local text may ONLY be returned when the active model runs locally
          (`allow_authorized_local_fulltext=True`); remote model providers receive bibliographic
          metadata/notes only.
        - All other license statuses: metadata only.
        """
        started = time.perf_counter()
        citations_before = len(ctx.deps.citations_collected)

        def _traced(text: str, *, doc=None, blocked: bool = False, returned: bool = False, label: str = "") -> str:
            record_document(
                ctx.deps,
                document_id=document_id,
                doc=doc,
                load_local_text=load_local_text,
                local_text_returned=returned,
                blocked_for_remote=blocked,
                label=label,
                latency_ms=(time.perf_counter() - started) * 1000,
                tool_return=text,
                citations_added=ctx.deps.citations_collected[citations_before:],
            )
            return text

        # Always inspect metadata first before deciding whether local fulltext may leave the host.
        doc = await sync_to_async(
            ctx.deps.retrieval_service.get_document,
            thread_sensitive=True,
        )(document_id, load_local_text=False)

        if doc is None:
            ctx.deps.tool_audit_log.append(
                {
                    "tool": "get_source_document",
                    "document_id": document_id,
                    "found": False,
                    "load_local_text": load_local_text,
                }
            )
            return _traced(f"DOCUMENT_NOT_FOUND: 未找到原始文献 {document_id!r}。")

        local_text_blocked_for_remote = False
        if load_local_text:
            can_send_local_text = doc.license_status == "public_domain" or (
                doc.license_status == "authorized_local"
                and ctx.deps.allow_authorized_local_fulltext
            )
            if can_send_local_text:
                doc_with_text = await sync_to_async(
                    ctx.deps.retrieval_service.get_document,
                    thread_sensitive=True,
                )(document_id, load_local_text=True)
                if doc_with_text is not None:
                    doc = doc_with_text
            elif doc.license_status == "authorized_local":
                local_text_blocked_for_remote = True

        ctx.deps.tool_audit_log.append(
            {
                "tool": "get_source_document",
                "document_id": document_id,
                "found": True,
                "load_local_text": load_local_text,
                "local_text_returned": bool(doc.local_text),
                "blocked_for_remote_model": local_text_blocked_for_remote,
            }
        )

        label = ""
        if doc.verification_status == "verified":
            label = _format_source_label(doc.doc_id, doc.title, doc.edition_or_version)
            ctx.deps.record_citation(label)

        lines = [
            f"doc_id: {doc.doc_id}",
            f"title: {doc.title}",
            f"authors_or_org: {doc.authors_or_org}",
            f"doc_type: {doc.doc_type} | publication_year: {doc.publication_year}",
            f"edition_or_version: {doc.edition_or_version}",
            f"standard_or_doi: {doc.standard_or_doi}",
            f"official_url: {doc.official_url}",
            f"verification_status: {doc.verification_status}",
            f"fulltext_status: {doc.fulltext_status} | license_status: {doc.license_status}",
            f"notes: {doc.notes}",
        ]
        if doc.verification_status == "verified":
            lines.append(f"出处标签：{label}")
        if doc.local_text and doc.license_status == "authorized_local":
            if not ctx.deps.allow_authorized_local_fulltext or ctx.deps.on_local_fulltext_read is None:
                return _traced("仅限本地使用，当前会话无法接收此文献全文。", doc=doc, blocked=True, label=label)
            ctx.deps.on_local_fulltext_read()
        if doc.local_text:
            lines.append(f"\n[已授权本地原文]\n{doc.local_text}")
        elif local_text_blocked_for_remote:
            lines.append(
                "[策略限制：该文献仅具本地保存授权（authorized_local），当前使用远端模型供应商，"
                "禁止向外部模型传输本地原文全文；仅返回已获准使用的书目与出处定位信息。]"
            )
        elif load_local_text:
            lines.append("[本地原文不可用：未保存本地文件或使用权限不允许直接读取本地全文]")
        return _traced(
            "\n".join(lines),
            doc=doc,
            blocked=local_text_blocked_for_remote,
            returned=bool(doc.local_text),
            label=label,
        )

    return toolset
