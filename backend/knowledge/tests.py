"""Unit tests for HerbLens Shared Knowledge ORM models, storage, checksums, and seeding."""

from __future__ import annotations

import tempfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.test import TestCase, override_settings

from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data
from knowledge.models import Document, KnowledgeEntry, KnowledgeSourceLink, Topic
from knowledge.services.curated import (
    has_markdown_changed,
    load_entry_markdown,
    register_knowledge_entry,
)
from knowledge.services.documents import register_document, verify_document_file_integrity


class KnowledgeDataModelTests(TestCase):
    def setUp(self) -> None:
        self.t_piman = Topic.objects.create(
            slug="piman",
            name="痞满",
            aliases=["胃痞"],
        )
        self.t_bumei = Topic.objects.create(
            slug="bumei",
            name="不寐",
            aliases=["失眠"],
        )
        self.t_weitong = Topic.objects.create(
            slug="weitong",
            name="胃痛",
            aliases=["胃脘痛"],
        )

    def test_single_document_links_multiple_topics_without_duplication(self) -> None:
        doc = register_document(
            doc_id="doc-textbook-sample",
            title="中医内科学测试教材",
            authors_or_org="测试编委会",
            doc_type=Document.DocType.TEXTBOOK,
            publication_year=2021,
            edition_or_version="第4版",
            official_url="https://example.org/textbook",
            fulltext_status=Document.FulltextStatus.OFFICIAL_EXTERNAL,
            license_status=Document.LicenseStatus.PUBLIC_READ_UNCONFIRMED,
            verification_status=Document.VerificationStatus.VERIFIED,
            index_status=Document.IndexStatus.INDEXED,
            topic_slugs=["piman", "bumei", "weitong"],
        )

        self.assertEqual(Document.objects.filter(doc_id="doc-textbook-sample").count(), 1)
        self.assertEqual(set(doc.topics.values_list("slug", flat=True)), {"piman", "bumei", "weitong"})
        self.assertIn(doc, self.t_piman.documents.all())
        self.assertIn(doc, self.t_bumei.documents.all())
        self.assertIn(doc, self.t_weitong.documents.all())

    def test_authorized_local_file_storage_checksum_and_duplicate_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=Path(tmp_media)):
                payload = "公有领域中医典籍测试文本：心下痞，按之濡。".encode("utf-8")
                doc = register_document(
                    doc_id="doc-classic-public-domain",
                    title="测试公有领域古籍节选",
                    doc_type=Document.DocType.CLASSIC,
                    fulltext_status=Document.FulltextStatus.OFFICIAL_LOCAL,
                    license_status=Document.LicenseStatus.PUBLIC_DOMAIN,
                    verification_status=Document.VerificationStatus.VERIFIED,
                    index_status=Document.IndexStatus.INDEXED,
                    topic_slugs=["piman"],
                    file_bytes=payload,
                    filename="classic_excerpt.txt",
                    file_type="txt",
                )

                self.assertTrue(doc.local_file.name.startswith("knowledge/documents/"))
                self.assertTrue(Path(doc.local_file.path).is_file())
                self.assertTrue(verify_document_file_integrity(doc))

                # Registering identical content under a different doc_id must fail deduplication.
                with self.assertRaises(ValidationError):
                    register_document(
                        doc_id="doc-classic-duplicate",
                        title="重复内容文献",
                        doc_type=Document.DocType.CLASSIC,
                        fulltext_status=Document.FulltextStatus.OFFICIAL_LOCAL,
                        license_status=Document.LicenseStatus.PUBLIC_DOMAIN,
                        verification_status=Document.VerificationStatus.VERIFIED,
                        index_status=Document.IndexStatus.INDEXED,
                        file_bytes=payload,
                        filename="dup.txt",
                        file_type="txt",
                    )

    def test_governance_blocks_unauthorized_file_save_and_unverified_indexing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=Path(tmp_media)):
                # Unknown/restricted license cannot persist local fulltext files.
                with self.assertRaises(ValidationError):
                    register_document(
                        doc_id="doc-restricted-file",
                        title="版权受限文献",
                        license_status=Document.LicenseStatus.RESTRICTED,
                        verification_status=Document.VerificationStatus.VERIFIED,
                        index_status=Document.IndexStatus.DEFERRED_LICENSE,
                        file_bytes=b"restricted fulltext",
                        filename="restricted.txt",
                    )

                # Unverified documents cannot enter default formal retrieval (index_status='indexed').
                with self.assertRaises(ValidationError):
                    register_document(
                        doc_id="doc-unverified-bad",
                        title="未核验资料",
                        license_status=Document.LicenseStatus.PUBLIC_DOMAIN,
                        verification_status=Document.VerificationStatus.UNVERIFIED,
                        index_status=Document.IndexStatus.INDEXED,
                    )

    def test_curated_markdown_registration_source_locators_and_change_detection(self) -> None:
        doc = register_document(
            doc_id="doc-source-a",
            title="测试共识",
            doc_type=Document.DocType.CONSENSUS,
            publication_year=2024,
            license_status=Document.LicenseStatus.PUBLIC_READ_UNCONFIRMED,
            verification_status=Document.VerificationStatus.VERIFIED,
            index_status=Document.IndexStatus.INDEXED,
            topic_slugs=["piman"],
        )

        with tempfile.TemporaryDirectory() as tmp_repo:
            repo_path = Path(tmp_repo)
            md_rel = "knowledge/curated/piman/test-entry.md"
            md_abs = repo_path / md_rel
            md_abs.parent.mkdir(parents=True, exist_ok=True)
            md_abs.write_text(
                "---\nentry_id: kn-test\n---\n\n# 测试知识\n\n这是用于验证 Markdown 变更检测的正文。\n",
                encoding="utf-8",
            )

            with override_settings(REPO_ROOT=repo_path):
                entry = register_knowledge_entry(
                    entry_id="kn-test",
                    title="测试知识条目",
                    markdown_path=md_rel,
                    entry_type=KnowledgeEntry.EntryType.SYNDROME,
                    summary="测试摘要",
                    version="1.0.0",
                    review_status=KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED,
                    index_status=KnowledgeEntry.IndexStatus.PRIORITY_INDEXED,
                    topic_slugs=["piman"],
                    source_links=[
                        {
                            "doc_id": doc.doc_id,
                            "section": "§3.1",
                            "page_range": "p.364",
                            "locator_note": "主症与次症条文",
                            "evidence_role": KnowledgeSourceLink.EvidenceRole.PRIMARY_SOURCE,
                        }
                    ],
                )

                md = load_entry_markdown(entry)
                self.assertIn("变更检测的正文", md.body)
                self.assertFalse(has_markdown_changed(entry))
                self.assertEqual(entry.source_links.count(), 1)
                link = entry.source_links.first()
                self.assertEqual(link.section, "§3.1")
                self.assertEqual(link.page_range, "p.364")

                # Modify Markdown on disk and confirm hash change detection works.
                md_abs.write_text(
                    "---\nentry_id: kn-test\n---\n\n# 测试知识\n\n正文已更新版本。\n",
                    encoding="utf-8",
                )
                self.assertTrue(has_markdown_changed(entry))

                # Draft entry must not be allowed into formal retrieval.
                with self.assertRaises(ValidationError):
                    register_knowledge_entry(
                        entry_id="kn-draft-invalid",
                        title="违规索引草稿",
                        markdown_path=md_rel,
                        review_status=KnowledgeEntry.ReviewStatus.DRAFT,
                        index_status=KnowledgeEntry.IndexStatus.INDEXED,
                    )


class SeedPimanPilotTests(TestCase):
    def test_seed_command_is_idempotent_and_preserves_tiered_index_states(self) -> None:
        call_command("seed_piman_pilot")
        counts_second = seed_piman_pilot_data()

        self.assertEqual(Topic.objects.count(), counts_second["topics"])
        self.assertEqual(Document.objects.count(), counts_second["documents"])
        self.assertEqual(KnowledgeEntry.objects.count(), counts_second["entries"])

        # S1 consensus is verified and indexed; 2018 reprint-based guideline remains unverified/stored_only.
        s1 = Document.objects.get(doc_id="doc-piman-consensus-2023")
        self.assertTrue(s1.is_retrieval_eligible)

        s5 = Document.objects.get(doc_id="doc-piman-guideline-2018")
        self.assertFalse(s5.is_retrieval_eligible)
        self.assertEqual(s5.verification_status, Document.VerificationStatus.UNVERIFIED)
        self.assertEqual(s5.index_status, Document.IndexStatus.STORED_ONLY)

        # GB/T standards have restricted copyright -> deferred_license, not fulltext indexed.
        s7 = Document.objects.get(doc_id="doc-gbt-15657-2021")
        self.assertEqual(s7.license_status, Document.LicenseStatus.RESTRICTED)
        self.assertEqual(s7.index_status, Document.IndexStatus.DEFERRED_LICENSE)
