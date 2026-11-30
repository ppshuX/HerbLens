"""Services for original Document registration, storage, checksum verification, and dedup."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Iterable

from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.db import transaction

from knowledge.models import Document, Topic


def compute_bytes_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def compute_file_sha256(file_path: Path) -> str:
    digest = hashlib.sha256()
    with file_path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_topics(topic_slugs: Iterable[str]) -> list[Topic]:
    slugs = [slug.strip() for slug in topic_slugs if slug and slug.strip()]
    if not slugs:
        return []
    existing = {t.slug: t for t in Topic.objects.filter(slug__in=slugs)}
    missing = [s for s in slugs if s not in existing]
    if missing:
        raise ValidationError(f"Unknown topic slug(s): {', '.join(missing)}")
    return [existing[s] for s in slugs]


@transaction.atomic
def register_document(
    *,
    doc_id: str,
    title: str,
    authors_or_org: str = "",
    doc_type: str = Document.DocType.OTHER,
    publication_year: int | None = None,
    edition_or_version: str = "",
    standard_or_doi: str = "",
    official_url: str = "",
    fulltext_status: str = Document.FulltextStatus.METADATA_ONLY,
    license_status: str = Document.LicenseStatus.UNKNOWN,
    verification_status: str = Document.VerificationStatus.UNVERIFIED,
    index_status: str = Document.IndexStatus.STORED_ONLY,
    topic_slugs: Iterable[str] = (),
    notes: str = "",
    file_bytes: bytes | None = None,
    filename: str = "",
    file_type: str = "",
) -> Document:
    """Create or update a Document with optional authorized local file storage and SHA-256 dedup."""

    topics = resolve_topics(topic_slugs)
    sha256_value = ""
    if file_bytes is not None:
        if license_status in {Document.LicenseStatus.UNKNOWN, Document.LicenseStatus.RESTRICTED}:
            raise ValidationError(
                "Cannot save local fulltext file when license_status is unknown or restricted."
            )
        sha256_value = compute_bytes_sha256(file_bytes)
        dup = Document.objects.filter(sha256=sha256_value).exclude(doc_id=doc_id).first()
        if dup is not None:
            raise ValidationError(
                f"Duplicate document content detected: matches existing document '{dup.doc_id}' (sha256={sha256_value[:12]})."
            )

    doc = Document.objects.filter(doc_id=doc_id).first() or Document(doc_id=doc_id)
    doc.title = title
    doc.authors_or_org = authors_or_org
    doc.doc_type = doc_type
    doc.publication_year = publication_year
    doc.edition_or_version = edition_or_version
    doc.standard_or_doi = standard_or_doi
    doc.official_url = official_url
    doc.fulltext_status = fulltext_status
    doc.license_status = license_status
    doc.verification_status = verification_status
    doc.index_status = index_status
    doc.notes = notes
    if file_type:
        doc.file_type = file_type

    if file_bytes is not None:
        safe_name = filename or f"{doc_id}.{file_type or 'txt'}"
        doc.sha256 = sha256_value
        if not doc.file_type and "." in safe_name:
            doc.file_type = safe_name.rsplit(".", 1)[-1].lower()
        # Replace prior local file only when content changed or absent.
        if doc.local_file and doc.local_file.name:
            doc.local_file.delete(save=False)
        doc.local_file.save(safe_name, ContentFile(file_bytes), save=False)

    doc.full_clean()
    doc.save()
    if topics:
        doc.topics.set(topics)
    return doc


def verify_document_file_integrity(doc: Document) -> bool:
    """Verify that a stored local document file exists and matches its recorded SHA-256."""
    if not doc.local_file:
        return False
    file_path = Path(doc.local_file.path)
    if not file_path.is_file():
        return False
    if not doc.sha256:
        return False
    return compute_file_sha256(file_path) == doc.sha256
