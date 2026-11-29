"""Integration and end-to-end tests for Knowledge Retrieval, Skill sources.md, and Runtime."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Sequence

from django.conf import settings
from django.test import TestCase, override_settings

from agent_runtime.consultation_pipeline import run_knowledge_assisted_turn
from agent_runtime.knowledge_retrieval import (
    KnowledgeRetrievalService,
    RetrievalResult,
    get_document,
    get_knowledge,
    search_knowledge,
)
from agent_runtime.knowledge_retrieval.backends.base import RetrievalBackend
from agent_runtime.skill_loader import load_skill
from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data
from knowledge.models import Document, KnowledgeEntry
from knowledge.services.curated import register_knowledge_entry
from knowledge.services.documents import register_document


class KnowledgeRetrievalAndSkillTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        seed_piman_pilot_data()

    def test_search_piman_differentiation_returns_ranked_hit_with_source_locators(self) -> None:
        result = search_knowledge("痰湿内阻和脾胃湿热怎么鉴别？", limit=5)

        self.assertTrue(result.sufficient_local_hits)
        self.assertGreaterEqual(len(result.hits), 2)
        self.assertEqual(result.hits[0].knowledge_id, "kn-piman-diff-pairs")

        top = result.hits[0]
        self.assertIn("piman", top.topics)
        self.assertTrue(any(s.doc_id == "doc-piman-consensus-2023" for s in top.sources))
        self.assertTrue(any("364" in s.page_range for s in top.sources))
        self.assertEqual(top.review_status, KnowledgeEntry.ReviewStatus.SOURCE_VERIFIED)

    def test_search_piman_safety_and_version_diff(self) -> None:
        safety_res = search_knowledge("痞满有哪些报警征象需要注意？", topics=["痞满"])
        self.assertTrue(safety_res.sufficient_local_hits)
        self.assertEqual(safety_res.hits[0].knowledge_id, "kn-piman-overview-safety")
        self.assertTrue(any(s.doc_id == "doc-fd-caim-2025" for s in safety_res.hits[0].sources))

        alarm_res = search_knowledge("进行性吞咽困难伴消瘦需要排查什么？")
        self.assertTrue(alarm_res.sufficient_local_hits)
        self.assertEqual(alarm_res.hits[0].knowledge_id, "kn-piman-overview-safety")

        diff_res = search_knowledge("功能性消化不良2024和2025版寒热错杂版本差异", topics=["FD"])
        self.assertTrue(diff_res.sufficient_local_hits)
        self.assertEqual(diff_res.hits[0].knowledge_id, "kn-piman-fd-version-diff")

    def test_topic_alias_and_metadata_filtering(self) -> None:
        # Topic alias "胃痞" should resolve to canonical slug "piman".
        res = search_knowledge("七个证候 主症 次症", topics=["胃痞"], filters={"entry_type": "syndrome"})
        self.assertEqual(res.filtered_topics, ["piman"])
        self.assertEqual(len(res.hits), 1)
        self.assertEqual(res.hits[0].knowledge_id, "kn-piman-s1-syndromes")

        # Filtering on an unseeded topic cleanly returns empty hits.
        empty_topic = search_knowledge("证候鉴别", topics=["bumei"])
        self.assertFalse(empty_topic.sufficient_local_hits)
        self.assertEqual(empty_topic.hits, [])
        self.assertTrue(bool(empty_topic.empty_reason))

    def test_out_of_domain_bumei_query_returns_empty_without_false_positive(self) -> None:
        res = search_knowledge("不寐 入睡困难 心脾两虚和心肾不交怎么鉴别？")
        self.assertFalse(res.sufficient_local_hits)
        self.assertEqual(res.hits, [])
        self.assertTrue(bool(res.empty_reason))

    def test_unverified_and_draft_entries_never_leak_into_default_retrieval(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_repo:
            repo_path = Path(tmp_repo)
            draft_rel = "knowledge/curated/piman/draft-probe.md"
            draft_abs = repo_path / draft_rel
            draft_abs.parent.mkdir(parents=True, exist_ok=True)
            draft_abs.write_text(
                "# 未核验草稿\n\n独有未核验测试词甲乙丙丁，禁止进入正式检索。\n",
                encoding="utf-8",
            )
            with override_settings(REPO_ROOT=repo_path):
                register_knowledge_entry(
                    entry_id="kn-draft-probe",
                    title="独有未核验测试词甲乙丙丁",
                    markdown_path=draft_rel,
                    review_status=KnowledgeEntry.ReviewStatus.DRAFT,
                    index_status=KnowledgeEntry.IndexStatus.NOT_INDEXED,
                    topic_slugs=["piman"],
                )
                res = search_knowledge("独有未核验测试词甲乙丙丁")
                self.assertEqual(res.hits, [])
                self.assertFalse(res.sufficient_local_hits)
                self.assertIsNone(get_knowledge("kn-draft-probe"))
                self.assertIsNotNone(get_knowledge("kn-draft-probe", include_unverified=True))

    def test_get_knowledge_and_get_document_direct_lookup(self) -> None:
        detail = get_knowledge("kn-piman-s1-syndromes")
        self.assertIsNotNone(detail)
        self.assertIn("主症必备", detail.content)
        self.assertEqual(detail.sources[0].doc_id, "doc-piman-consensus-2023")
        self.assertIsNone(get_knowledge("kn-does-not-exist"))

        doc = get_document("doc-piman-consensus-2023")
        self.assertIsNotNone(doc)
        self.assertEqual(doc.publication_year, 2024)
        self.assertIn("10.3969/j.issn.1671-038X.2024.05.01", doc.standard_or_doi)
        self.assertIsNone(get_document("doc-does-not-exist"))

    def test_get_document_loads_authorized_local_text_only_when_permitted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_media:
            with override_settings(MEDIA_ROOT=Path(tmp_media)):
                register_document(
                    doc_id="doc-local-pd-probe",
                    title="公有领域古籍原文片段",
                    doc_type=Document.DocType.CLASSIC,
                    fulltext_status=Document.FulltextStatus.OFFICIAL_LOCAL,
                    license_status=Document.LicenseStatus.PUBLIC_DOMAIN,
                    verification_status=Document.VerificationStatus.VERIFIED,
                    index_status=Document.IndexStatus.INDEXED,
                    file_bytes="心下痞，按之濡，其脉关上浮者。".encode("utf-8"),
                    filename="shanghan_154.txt",
                    file_type="txt",
                )
                doc_detail = get_document("doc-local-pd-probe", load_local_text=True)
                self.assertIsNotNone(doc_detail)
                self.assertTrue(doc_detail.has_local_file)
                self.assertIn("心下痞，按之濡", doc_detail.local_text or "")

    def test_inquire_tree_skill_sources_md_contract_and_anchor_compatibility(self) -> None:
        skill = load_skill("inquire-tree")
        self.assertEqual(skill.name, "inquire-tree")
        self.assertEqual(skill.routing.retrieval_policy, "local_first")
        self.assertIn("piman", skill.routing.local_topics)
        self.assertTrue(skill.routing.external_escalation_enabled)

        raw = skill.routing.raw_markdown
        # Preserve all anchors referenced by tcm-methodology.md, report-template.md, safety-and-limits.md, and Atlas.
        for anchor in (
            '<a id="syndrome-sources"></a>',
            '<a id="teaching"></a>',
            '<a id="ten"></a>',
            '<a id="cases"></a>',
            '<a id="report-sources"></a>',
            '<a id="safety"></a>',
            '<a id="review"></a>',
        ):
            self.assertIn(anchor, raw)

        # sources.md must point to unified Knowledge Retrieval without hardcoding a vector DB.
        self.assertIn("search_knowledge", raw)
        self.assertIn("get_document", raw)
        for forbidden_impl in ("chroma", "pinecone", "qdrant", "milvus", "faiss", "weaviate"):
            self.assertNotIn(forbidden_impl, raw.lower())

        # Ensure sources.md stays a compact router rather than copying the full 7-syndrome curated body.
        self.assertNotIn("B04.06.03.01.02.05", raw)
        self.assertNotIn("胃中振水音", raw)

    def test_e2e_piman_local_hit_hides_internal_retrieval_details(self) -> None:
        outcome = run_knowledge_assisted_turn(
            skill_name="inquire-tree",
            user_query="最近饭后胃胀，痰湿内阻和脾胃湿热怎么鉴别？",
            topics=["piman"],
        )

        self.assertFalse(outcome.needs_external_search)
        self.assertTrue(outcome.uncertainty_preserved)
        self.assertFalse(outcome.llm_connected)
        self.assertGreaterEqual(len(outcome.citations), 1)
        self.assertTrue(any("痞满中医诊疗专家共识（2023）" in c for c in outcome.citations))
        self.assertGreaterEqual(len(outcome.work_material.referenced_documents), 1)

        # User-facing output must stay dialogue-centric and never leak technical retrieval internals.
        for leaked_token in ("internal_score", "mvp_keyword", "BM25", "chunk", "total_candidates_checked"):
            self.assertNotIn(leaked_token, outcome.user_response)

    def test_e2e_local_miss_escalates_to_external_authority_and_preserves_uncertainty(self) -> None:
        outcome = run_knowledge_assisted_turn(
            skill_name="inquire-tree",
            user_query="最近一个月入睡困难，心脾两虚和心肾不交怎么鉴别？",
        )

        self.assertTrue(outcome.needs_external_search)
        self.assertTrue(outcome.work_material.escalate_to_external_authority)
        self.assertEqual(outcome.citations, [])
        self.assertTrue(outcome.uncertainty_preserved)
        self.assertIn("暂不能给出可靠的辨证倾向结论", outcome.user_response)
        self.assertIn("sources.md", outcome.work_material.external_authority_guidance)

    def test_pluggable_backend_allows_future_rag_without_changing_skill(self) -> None:
        class DummyFutureRagBackend(RetrievalBackend):
            name = "future_hybrid_rag_stub"

            def search(
                self,
                query: str,
                *,
                topics: Sequence[str] | None = None,
                filters: dict[str, Any] | None = None,
                limit: int = 5,
            ) -> RetrievalResult:
                return RetrievalResult(
                    query=query,
                    hits=[],
                    total_candidates_checked=0,
                    filtered_topics=list(topics or []),
                    backend_name=self.name,
                    sufficient_local_hits=False,
                    empty_reason="future rag stub empty",
                )

        custom_service = KnowledgeRetrievalService(backend=DummyFutureRagBackend())
        outcome = run_knowledge_assisted_turn(
            skill_name="inquire-tree",
            user_query="痞满证候",
            retrieval_service=custom_service,
        )
        self.assertEqual(outcome.work_material.retrieval_result.backend_name, "future_hybrid_rag_stub")
        self.assertTrue(outcome.needs_external_search)

    def test_skill_other_reference_files_remain_intact(self) -> None:
        # Confirm we did not disturb inquire-tree's other 7 files.
        skill_root = Path(settings.SKILLS_DIR) / "inquire-tree"
        for rel in (
            "SKILL.md",
            "references/interaction.md",
            "references/inquiry-method.md",
            "references/diagnosis-method.md",
            "references/report-template.md",
            "references/tcm-methodology.md",
            "references/safety-and-limits.md",
            "references/sources.md",
        ):
            self.assertTrue((skill_root / rel).is_file(), f"Missing skill file: {rel}")
