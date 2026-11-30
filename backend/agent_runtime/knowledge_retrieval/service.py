"""Unified internal Knowledge Retrieval service for HerbLens Agent Runtime."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Sequence

from agent_runtime.knowledge_retrieval.backends.base import RetrievalBackend
from agent_runtime.knowledge_retrieval.backends.mvp_keyword import (
    ELIGIBLE_INDEX_STATUSES,
    ELIGIBLE_REVIEW_STATUSES,
    MvpKeywordBackend,
    build_source_refs,
)
from agent_runtime.knowledge_retrieval.types import DocumentDetail, KnowledgeDetail, RetrievalResult
from knowledge.models import Document, KnowledgeEntry
from knowledge.services.curated import load_entry_markdown


class KnowledgeRetrievalService:
    """Stable Runtime interface decoupling Skills from concrete retrieval backends."""

    def __init__(self, backend: RetrievalBackend | None = None) -> None:
        self._backend = backend or MvpKeywordBackend()

    @property
    def backend_name(self) -> str:
        return self._backend.name

    def search_knowledge(
        self,
        query: str,
        topics: Sequence[str] | None = None,
        filters: dict[str, Any] | None = None,
        limit: int = 5,
    ) -> RetrievalResult:
        """Search verified shared Knowledge assets via the configured retrieval backend."""
        return self._backend.search(query, topics=topics, filters=filters, limit=limit)

    def get_knowledge(
        self,
        knowledge_id: str,
        *,
        include_unverified: bool = False,
    ) -> KnowledgeDetail | None:
        """Fetch a curated KnowledgeEntry with full Markdown body and provenance links."""
        qs = KnowledgeEntry.objects.prefetch_related("topics", "source_links__document")
        if not include_unverified:
            qs = qs.filter(
                review_status__in=ELIGIBLE_REVIEW_STATUSES,
                index_status__in=ELIGIBLE_INDEX_STATUSES,
            )
        entry = qs.filter(entry_id=knowledge_id).first()
        if entry is None:
            return None

        md_doc = load_entry_markdown(entry)
        return KnowledgeDetail(
            knowledge_id=entry.entry_id,
            title=entry.title,
            entry_type=entry.entry_type,
            summary=entry.summary,
            topics=[t.slug for t in entry.topics.all()],
            version=entry.version,
            review_status=entry.review_status,
            clinical_review_note=entry.clinical_review_note,
            index_status=entry.index_status,
            markdown_path=entry.markdown_path,
            content_sha256=entry.content_sha256,
            content=md_doc.body,
            sources=build_source_refs(entry),
        )

    def get_document(
        self,
        document_id: str,
        *,
        load_local_text: bool = False,
    ) -> DocumentDetail | None:
        """Fetch an original Document's metadata, rights/verification state, and optional local text."""
        doc = Document.objects.prefetch_related("topics").filter(doc_id=document_id).first()
        if doc is None:
            return None

        has_local = bool(doc.local_file and doc.local_file.name)
        local_path = ""
        local_text: str | None = None
        if has_local:
            local_path = doc.local_file.name
            if (
                load_local_text
                and doc.license_status
                in {Document.LicenseStatus.AUTHORIZED_LOCAL, Document.LicenseStatus.PUBLIC_DOMAIN}
                and doc.file_type.lower() in {"txt", "md", "markdown"}
            ):
                disk_path = Path(doc.local_file.path)
                if disk_path.is_file():
                    local_text = disk_path.read_text(encoding="utf-8")

        return DocumentDetail(
            doc_id=doc.doc_id,
            title=doc.title,
            authors_or_org=doc.authors_or_org,
            doc_type=doc.doc_type,
            publication_year=doc.publication_year,
            edition_or_version=doc.edition_or_version,
            standard_or_doi=doc.standard_or_doi,
            official_url=doc.official_url,
            topics=[t.slug for t in doc.topics.all()],
            fulltext_status=doc.fulltext_status,
            license_status=doc.license_status,
            verification_status=doc.verification_status,
            index_status=doc.index_status,
            has_local_file=has_local,
            local_file_path=local_path,
            file_type=doc.file_type,
            sha256=doc.sha256,
            notes=doc.notes,
            local_text=local_text,
        )


_default_service = KnowledgeRetrievalService()


def search_knowledge(
    query: str,
    topics: Sequence[str] | None = None,
    filters: dict[str, Any] | None = None,
    limit: int = 5,
) -> RetrievalResult:
    return _default_service.search_knowledge(query, topics=topics, filters=filters, limit=limit)


def get_knowledge(
    knowledge_id: str,
    *,
    include_unverified: bool = False,
) -> KnowledgeDetail | None:
    return _default_service.get_knowledge(knowledge_id, include_unverified=include_unverified)


def get_document(
    document_id: str,
    *,
    load_local_text: bool = False,
) -> DocumentDetail | None:
    return _default_service.get_document(document_id, load_local_text=load_local_text)
