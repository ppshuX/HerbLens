"""Data structures returned by Agent Runtime Knowledge Retrieval."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SourceRef:
    """Traceable reference to an original Document with section/page locators."""

    doc_id: str
    title: str
    authors_or_org: str
    edition_or_version: str
    standard_or_doi: str
    official_url: str
    section: str
    page_range: str
    locator_note: str
    evidence_role: str
    verification_status: str
    license_status: str
    fulltext_status: str


@dataclass(frozen=True)
class KnowledgeHit:
    """A single retrieved knowledge item for internal Agent consumption."""

    knowledge_id: str
    title: str
    entry_type: str
    topics: list[str]
    excerpt: str
    content: str
    version: str
    review_status: str
    clinical_review_note: str
    index_status: str
    markdown_path: str
    sources: list[SourceRef] = field(default_factory=list)
    internal_score: float = 0.0


@dataclass(frozen=True)
class RetrievalResult:
    """Structured result of search_knowledge(); explicitly marks empty hits."""

    query: str
    hits: list[KnowledgeHit]
    total_candidates_checked: int
    filtered_topics: list[str]
    backend_name: str
    sufficient_local_hits: bool
    empty_reason: str = ""
    # Backend-specific processing details (terms, per-candidate score and outcome, filtered-out
    # entries) for quality tooling only; never rendered into model or user-facing text.
    diagnostics: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class KnowledgeDetail:
    """Full curated KnowledgeEntry with Markdown content and provenance links."""

    knowledge_id: str
    title: str
    entry_type: str
    summary: str
    topics: list[str]
    version: str
    review_status: str
    clinical_review_note: str
    index_status: str
    markdown_path: str
    content_sha256: str
    content: str
    sources: list[SourceRef] = field(default_factory=list)


@dataclass(frozen=True)
class DocumentDetail:
    """Original Document metadata, governance status, and optional authorized local text."""

    doc_id: str
    title: str
    authors_or_org: str
    doc_type: str
    publication_year: int | None
    edition_or_version: str
    standard_or_doi: str
    official_url: str
    topics: list[str]
    fulltext_status: str
    license_status: str
    verification_status: str
    index_status: str
    has_local_file: bool
    local_file_path: str
    file_type: str
    sha256: str
    notes: str
    local_text: str | None = None
