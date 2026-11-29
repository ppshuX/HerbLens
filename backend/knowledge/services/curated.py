"""Services for curated Markdown KnowledgeEntry loading, frontmatter parsing, and syncing."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

import yaml
from django.core.exceptions import ValidationError
from django.db import transaction

from knowledge.models import Document, KnowledgeEntry, KnowledgeSourceLink
from knowledge.services.documents import resolve_topics


@dataclass(frozen=True)
class MarkdownDocument:
    frontmatter: dict[str, Any]
    body: str
    raw_text: str
    sha256: str


def parse_markdown_text(raw_text: str) -> MarkdownDocument:
    """Split optional YAML frontmatter from Markdown body and compute content SHA-256."""
    normalized = raw_text.replace("\r\n", "\n")
    frontmatter: dict[str, Any] = {}
    body = normalized
    if normalized.startswith("---\n"):
        end_idx = normalized.find("\n---\n", 4)
        if end_idx != -1:
            fm_block = normalized[4:end_idx]
            parsed = yaml.safe_load(fm_block) or {}
            if not isinstance(parsed, dict):
                raise ValidationError("Markdown YAML frontmatter must be a mapping.")
            frontmatter = parsed
            body = normalized[end_idx + 5 :].lstrip("\n")
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return MarkdownDocument(frontmatter=frontmatter, body=body, raw_text=normalized, sha256=digest)


def load_entry_markdown(entry: KnowledgeEntry) -> MarkdownDocument:
    """Read and parse the Markdown file referenced by a KnowledgeEntry."""
    path = entry.resolve_markdown_path()
    if not path.is_file():
        raise FileNotFoundError(f"Curated Markdown file not found: {path}")
    return parse_markdown_text(path.read_text(encoding="utf-8"))


def has_markdown_changed(entry: KnowledgeEntry) -> bool:
    """Return True if the Markdown file on disk differs from entry.content_sha256."""
    doc = load_entry_markdown(entry)
    return doc.sha256 != entry.content_sha256


@transaction.atomic
def register_knowledge_entry(
    *,
    entry_id: str,
    title: str,
    markdown_path: str,
    entry_type: str = KnowledgeEntry.EntryType.OVERVIEW,
    summary: str = "",
    version: str = "0.1.0",
    review_status: str = KnowledgeEntry.ReviewStatus.DRAFT,
    clinical_review_note: str = "",
    index_status: str = KnowledgeEntry.IndexStatus.NOT_INDEXED,
    topic_slugs: Iterable[str] = (),
    source_links: Iterable[dict[str, str]] = (),
) -> KnowledgeEntry:
    """Register or update a curated KnowledgeEntry and its Document provenance links."""
    topics = resolve_topics(topic_slugs)

    entry = KnowledgeEntry.objects.filter(entry_id=entry_id).first() or KnowledgeEntry(entry_id=entry_id)
    entry.title = title
    entry.entry_type = entry_type
    entry.summary = summary
    entry.markdown_path = markdown_path.replace("\\", "/")
    entry.version = version
    entry.review_status = review_status
    entry.clinical_review_note = clinical_review_note
    entry.index_status = index_status

    md_doc = load_entry_markdown(entry)
    entry.content_sha256 = md_doc.sha256

    entry.full_clean()
    entry.save()
    if topics:
        entry.topics.set(topics)

    link_specs = list(source_links)
    if link_specs:
        entry.source_links.all().delete()
        for spec in link_specs:
            doc = Document.objects.get(doc_id=spec["doc_id"])
            link = KnowledgeSourceLink(
                entry=entry,
                document=doc,
                section=spec.get("section", ""),
                page_range=spec.get("page_range", ""),
                locator_note=spec.get("locator_note", ""),
                evidence_role=spec.get("evidence_role", KnowledgeSourceLink.EvidenceRole.PRIMARY_SOURCE),
            )
            link.full_clean()
            link.save()

    return entry
