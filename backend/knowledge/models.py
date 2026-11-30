"""Django ORM models for HerbLens Shared Knowledge Foundation (MVP).

Design invariants:
- Original documents (Document) are stored independently once and linked M2M to Topics.
- Document credibility (verification_status), full-text availability (fulltext_status),
  usage rights (license_status), and retrieval eligibility (index_status) are tracked
  orthogonally to enforce tiered indexing.
- Curated professional knowledge (KnowledgeEntry) keeps its body in Markdown files and
  stores lightweight metadata + provenance links (KnowledgeSourceLink) in SQLite/ORM.
"""

from __future__ import annotations

from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models


class Topic(models.Model):
    """Knowledge topic / disease or domain theme (e.g., piman, functional-dyspepsia)."""

    slug = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=120)
    aliases = models.JSONField(default=list, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["slug"]

    def __str__(self) -> str:
        return f"{self.name} ({self.slug})"


class Document(models.Model):
    """Metadata registry for an independent original professional document.

    Binary/text files are stored via Django FileField under MEDIA_ROOT/knowledge/documents/
    only when local retention is legally permitted; otherwise bibliographic metadata,
    DOI/standard code, and official_url are preserved without unauthorized copies.
    """

    class DocType(models.TextChoices):
        CONSENSUS = "consensus", "专家共识"
        GUIDELINE = "guideline", "临床指南"
        STANDARD = "standard", "国家/行业标准"
        TEXTBOOK = "textbook", "规划教材"
        PAPER = "paper", "学术论文"
        CLASSIC = "classic", "中医古籍"
        REGULATION = "regulation", "法规/规范"
        OTHER = "other", "其他专业资料"

    class FulltextStatus(models.TextChoices):
        OFFICIAL_LOCAL = "official_local", "官方全文已本地保存"
        OFFICIAL_EXTERNAL = "official_external", "官方全文在线可核（未本地打包）"
        PARTIAL_OFFICIAL = "partial_official", "仅官方摘要或部分正文"
        THIRD_PARTY_ONLY = "third_party_only", "仅第三方转载（待原刊复核）"
        METADATA_ONLY = "metadata_only", "仅书目或题录元数据"

    class LicenseStatus(models.TextChoices):
        AUTHORIZED_LOCAL = "authorized_local", "已获本地保存与内部检索授权"
        PUBLIC_DOMAIN = "public_domain", "公有领域"
        PUBLIC_READ_UNCONFIRMED = "public_read_unconfirmed", "公开可读但全文再许可未确认"
        RESTRICTED = "restricted", "版权受限（不得入库全文）"
        UNKNOWN = "unknown", "使用权限未核实"

    class VerificationStatus(models.TextChoices):
        VERIFIED = "verified", "来源已核验"
        UNVERIFIED = "unverified", "尚未核验"
        DEPRECATED = "deprecated", "已过期或被替代"

    class IndexStatus(models.TextChoices):
        INDEXED = "indexed", "进入正式检索范围"
        STORED_ONLY = "stored_only", "仅保存不进入默认检索"
        DEFERRED_LICENSE = "deferred_license", "权限不明暂缓索引"
        DEPRIORITIZED = "deprioritized", "过期降权"

    doc_id = models.SlugField(max_length=100, unique=True)
    title = models.CharField(max_length=255)
    authors_or_org = models.CharField(max_length=255, blank=True)
    doc_type = models.CharField(max_length=32, choices=DocType.choices, default=DocType.OTHER)
    publication_year = models.PositiveIntegerField(null=True, blank=True)
    edition_or_version = models.CharField(max_length=120, blank=True)
    standard_or_doi = models.CharField(max_length=160, blank=True)
    official_url = models.URLField(max_length=500, blank=True)

    # Local storage path managed by Django storage (MEDIA_ROOT/knowledge/documents/).
    local_file = models.FileField(upload_to="knowledge/documents/", blank=True)
    file_type = models.CharField(max_length=32, blank=True)
    sha256 = models.CharField(max_length=64, blank=True, db_index=True)

    # Orthogonal governance fields required for tiered indexing.
    fulltext_status = models.CharField(
        max_length=32,
        choices=FulltextStatus.choices,
        default=FulltextStatus.METADATA_ONLY,
    )
    license_status = models.CharField(
        max_length=32,
        choices=LicenseStatus.choices,
        default=LicenseStatus.UNKNOWN,
    )
    verification_status = models.CharField(
        max_length=32,
        choices=VerificationStatus.choices,
        default=VerificationStatus.UNVERIFIED,
    )
    index_status = models.CharField(
        max_length=32,
        choices=IndexStatus.choices,
        default=IndexStatus.STORED_ONLY,
    )

    topics = models.ManyToManyField(Topic, related_name="documents", blank=True)
    notes = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["doc_id"]
        constraints = [
            models.UniqueConstraint(
                fields=["sha256"],
                condition=~models.Q(sha256=""),
                name="unique_nonempty_document_sha256",
            )
        ]

    def clean(self) -> None:
        super().clean()
        # Prevent indexing unverified or license-unclear documents by mistake.
        if self.index_status == self.IndexStatus.INDEXED:
            if self.verification_status != self.VerificationStatus.VERIFIED:
                raise ValidationError(
                    "Unverified or deprecated documents cannot enter default formal retrieval (index_status='indexed')."
                )
            if self.license_status in {self.LicenseStatus.UNKNOWN, self.LicenseStatus.RESTRICTED}:
                raise ValidationError(
                    "Documents with unknown or restricted license cannot be marked as formally indexed."
                )
        if self.local_file and self.license_status in {
            self.LicenseStatus.UNKNOWN,
            self.LicenseStatus.RESTRICTED,
        }:
            raise ValidationError(
                "Local fulltext files may only be stored when retention permission is confirmed."
            )

    @property
    def is_retrieval_eligible(self) -> bool:
        return (
            self.verification_status == self.VerificationStatus.VERIFIED
            and self.index_status == self.IndexStatus.INDEXED
            and self.license_status
            not in {self.LicenseStatus.UNKNOWN, self.LicenseStatus.RESTRICTED}
        )

    def __str__(self) -> str:
        return f"{self.doc_id}: {self.title}"


class KnowledgeEntry(models.Model):
    """Metadata for a curated Markdown knowledge asset shared across Skills.

    The body stays in a Markdown file on disk (markdown_path relative to REPO_ROOT)
    to avoid duplicating large text blocks in SQLite.
    """

    class EntryType(models.TextChoices):
        OVERVIEW = "overview", "基础概念与边界"
        SYNDROME = "syndrome", "证候条目"
        DIFFERENTIATION = "differentiation", "鉴别对比"
        SAFETY_BOUNDARY = "safety_boundary", "安全分流与红线"
        VERSION_DIFF = "version_diff", "版本差异对照"
        TERMINOLOGY = "terminology", "术语与代码"

    class ReviewStatus(models.TextChoices):
        DRAFT = "draft", "草稿（不参与默认检索）"
        PENDING_REVIEW = "pending_review", "待核验（不参与默认检索）"
        SOURCE_VERIFIED = "source_verified", "来源原文已核验（待临床专家审阅）"
        EXPERT_REVIEWED = "expert_reviewed", "中医专业人员已审核"
        DEPRECATED = "deprecated", "已过期或被替代"

    class IndexStatus(models.TextChoices):
        PRIORITY_INDEXED = "priority_indexed", "高价值优先检索"
        INDEXED = "indexed", "正常参与检索"
        NOT_INDEXED = "not_indexed", "暂不参与默认检索"
        DEPRIORITIZED = "deprioritized", "已降权"

    entry_id = models.SlugField(max_length=100, unique=True)
    title = models.CharField(max_length=255)
    entry_type = models.CharField(
        max_length=32,
        choices=EntryType.choices,
        default=EntryType.OVERVIEW,
    )
    summary = models.CharField(max_length=500, blank=True)
    topics = models.ManyToManyField(Topic, related_name="knowledge_entries", blank=True)

    # Repo-relative path to the Markdown file, e.g. knowledge/curated/piman/01-overview-and-safety.md
    markdown_path = models.CharField(max_length=300, unique=True)
    content_sha256 = models.CharField(max_length=64, blank=True)
    version = models.CharField(max_length=32, default="0.1.0")

    review_status = models.CharField(
        max_length=32,
        choices=ReviewStatus.choices,
        default=ReviewStatus.DRAFT,
    )
    clinical_review_note = models.CharField(max_length=300, blank=True)
    index_status = models.CharField(
        max_length=32,
        choices=IndexStatus.choices,
        default=IndexStatus.NOT_INDEXED,
    )

    documents = models.ManyToManyField(
        Document,
        through="KnowledgeSourceLink",
        related_name="knowledge_entries",
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["entry_id"]

    def resolve_markdown_path(self) -> Path:
        repo_root = Path(settings.REPO_ROOT).resolve()
        candidate = (repo_root / self.markdown_path).resolve()
        try:
            candidate.relative_to(repo_root)
        except ValueError as exc:
            raise ValidationError(f"markdown_path escapes repository root: {self.markdown_path}") from exc
        return candidate

    def clean(self) -> None:
        super().clean()
        if self.index_status in {self.IndexStatus.PRIORITY_INDEXED, self.IndexStatus.INDEXED}:
            if self.review_status not in {
                self.ReviewStatus.SOURCE_VERIFIED,
                self.ReviewStatus.EXPERT_REVIEWED,
            }:
                raise ValidationError(
                    "Draft, pending_review, or deprecated entries cannot enter default formal retrieval."
                )

    @property
    def is_retrieval_eligible(self) -> bool:
        return (
            self.review_status
            in {self.ReviewStatus.SOURCE_VERIFIED, self.ReviewStatus.EXPERT_REVIEWED}
            and self.index_status
            in {self.IndexStatus.PRIORITY_INDEXED, self.IndexStatus.INDEXED}
        )

    def __str__(self) -> str:
        return f"{self.entry_id}: {self.title}"


class KnowledgeSourceLink(models.Model):
    """Provenance link binding a KnowledgeEntry to a Document with section/page locators."""

    class EvidenceRole(models.TextChoices):
        PRIMARY_SOURCE = "primary_source", "核心原文依据"
        CROSS_CHECK = "cross_check", "版本交叉核对"
        TERMINOLOGY_REF = "terminology_ref", "术语与代码参考"
        RESEARCH_SYNTHESIS = "research_synthesis", "基于原文的研究归纳"

    entry = models.ForeignKey(
        KnowledgeEntry,
        on_delete=models.CASCADE,
        related_name="source_links",
    )
    document = models.ForeignKey(
        Document,
        on_delete=models.PROTECT,
        related_name="knowledge_links",
    )
    section = models.CharField(max_length=120, blank=True)
    page_range = models.CharField(max_length=80, blank=True)
    locator_note = models.CharField(max_length=255, blank=True)
    evidence_role = models.CharField(
        max_length=32,
        choices=EvidenceRole.choices,
        default=EvidenceRole.PRIMARY_SOURCE,
    )

    class Meta:
        ordering = ["entry_id", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["entry", "document", "section", "page_range"],
                name="unique_entry_doc_locator",
            )
        ]

    def __str__(self) -> str:
        loc = " ".join(part for part in [self.section, self.page_range] if part)
        return f"{self.entry.entry_id} -> {self.document.doc_id} ({loc or 'general'})"
