"""Integration tests for Knowledge Retrieval, Skill sources.md, and Runtime backend contracts.

Preserves all PR #3 Shared Knowledge Retrieval, tiered-indexing, provenance, and Skill contract
tests while migrating the former consultation_pipeline stub assertions to the Pydantic AI Runtime.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from pathlib import Path
from typing import Any, Sequence

from asgiref.sync import sync_to_async
from django.conf import settings
from django.test import TestCase, TransactionTestCase, override_settings
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from accounts.models import Account
from agent_runtime.conversation_service import ConsultationService, get_account_session_snapshot
from agent_runtime.knowledge_retrieval import (
    KnowledgeRetrievalService,
    RetrievalResult,
    get_document,
    get_knowledge,
    search_knowledge,
)
from agent_runtime.knowledge_retrieval.backends.base import RetrievalBackend
from agent_runtime.model_provider import ModelBundle
from agent_runtime.skill_loader import load_skill
from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data
from knowledge.models import Document, KnowledgeEntry
from knowledge.services.curated import register_knowledge_entry
from knowledge.services.documents import register_document


def _parse_sse_frames(chunks: list[bytes]) -> list[tuple[str, dict[str, Any]]]:
    raw = b"".join(chunks).decode("utf-8")
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        data_line = "{}"
        for line in block.splitlines():
            if line.startswith("event: "):
                ev_name = line[7:].strip()
            elif line.startswith("data: "):
                data_line = line[6:].strip()
        events.append((ev_name, json.loads(data_line)))
    return events


def _make_knowledge_tool_probe_model(query_to_search: str, topics: list[str] | None = None) -> FunctionModel:
    """Minimal deterministic FunctionModel exercising search_shared_knowledge via Pydantic AI."""

    async def stream_fn(messages: list[ModelMessage], info: AgentInfo):
        tool_returns: list[str] = []
        last_tool_text = ""
        for msg in reversed(messages):
            if isinstance(msg, ModelRequest):
                for part in msg.parts:
                    if isinstance(part, ToolReturnPart):
                        tool_returns.append(part.tool_name)
                        last_tool_text = str(part.content)
        if "search_shared_knowledge" not in tool_returns:
            payload: dict[str, Any] = {"query": query_to_search}
            if topics is not None:
                payload["topics"] = topics
            yield {
                0: DeltaToolCall(
                    name="search_shared_knowledge",
                    json_args=json.dumps(payload, ensure_ascii=False),
                )
            }
            return

        if "LOCAL_KNOWLEDGE_INSUFFICIENT" in last_tool_text:
            yield "当前本地已核验专业资料暂未覆盖该问题，因此暂不能给出可靠的辨证倾向结论，需进一步核查权威原文或线下诊察。"
        else:
            yield "已结合本地已核验的中医专业资料完成信息核对，相关要点仅用于问诊参考，不构成临床确诊。"

    return FunctionModel(stream_function=stream_fn)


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
        res = search_knowledge("七个证候 主症 次症", topics=["胃痞"], filters={"entry_type": "syndrome"})
        self.assertEqual(res.filtered_topics, ["piman"])
        self.assertEqual(len(res.hits), 1)
        self.assertEqual(res.hits[0].knowledge_id, "kn-piman-s1-syndromes")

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
        self.assertIn("interaction.md", skill.available_references)
        self.assertIn("diagnosis-method.md", skill.available_references)

        raw = skill.routing.raw_markdown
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

        self.assertIn("search_knowledge", raw)
        self.assertIn("get_document", raw)
        for forbidden_impl in ("chroma", "pinecone", "qdrant", "milvus", "faiss", "weaviate"):
            self.assertNotIn(forbidden_impl, raw.lower())

        self.assertNotIn("B04.06.03.01.02.05", raw)
        self.assertNotIn("胃中振水音", raw)

    def test_skill_other_reference_files_remain_intact(self) -> None:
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


class RuntimeKnowledgeBridgeTests(TransactionTestCase):
    def setUp(self) -> None:
        seed_piman_pilot_data()

    def test_runtime_piman_local_hit_hides_internal_retrieval_details(self) -> None:
        model = _make_knowledge_tool_probe_model("痰湿内阻和脾胃湿热怎么鉴别？", topics=["piman"])
        bundle = ModelBundle(consultation_model=model, convergence_model=model, report_model=model)
        service = ConsultationService(model_bundle=bundle)

        async def _run():
            acc = await sync_to_async(Account.objects.create_user)()
            session, lock_token, _, _ = await service.acquire_turn_session(
                account=acc,
                initial_skill="inquire-tree",
            )
            chunks = [
                c
                async for c in service.stream_turn(
                    account=acc,
                    session=session,
                    lock_token=lock_token,
                    user_message="最近饭后胃胀，痰湿内阻和脾胃湿热怎么鉴别？",
                )
            ]
            snap = await get_account_session_snapshot(session.session_id, account=acc)
            return _parse_sse_frames(chunks), snap

        events, snap = asyncio.run(_run())
        self.assertIsNotNone(snap)
        self.assertGreaterEqual(len(snap["citations"]), 1)
        self.assertTrue(any("痞满中医诊疗专家共识（2023）" in c for c in snap["citations"]))

        all_sse_payload = "\n".join(json.dumps(p, ensure_ascii=False) for _, p in events)
        for leaked_token in ("internal_score", "mvp_keyword", "BM25", "chunk", "total_candidates_checked"):
            self.assertNotIn(leaked_token, all_sse_payload)

    def test_runtime_local_miss_preserves_uncertainty(self) -> None:
        model = _make_knowledge_tool_probe_model("不寐 入睡困难 心脾两虚和心肾不交怎么鉴别？")
        bundle = ModelBundle(consultation_model=model, convergence_model=model, report_model=model)
        service = ConsultationService(model_bundle=bundle)

        async def _run():
            acc = await sync_to_async(Account.objects.create_user)()
            session, lock_token, _, _ = await service.acquire_turn_session(
                account=acc,
                initial_skill="inquire-tree",
            )
            chunks = [
                c
                async for c in service.stream_turn(
                    account=acc,
                    session=session,
                    lock_token=lock_token,
                    user_message="最近一个月入睡困难，心脾两虚和心肾不交怎么鉴别？",
                )
            ]
            snap = await get_account_session_snapshot(session.session_id, account=acc)
            return _parse_sse_frames(chunks), snap

        events, snap = asyncio.run(_run())
        text = "".join(p["text"] for name, p in events if name == "delta")
        self.assertEqual(snap["citations"], [])
        self.assertIn("暂不能给出可靠的辨证倾向结论", text)

    def test_pluggable_backend_allows_future_rag_without_changing_skill(self) -> None:
        called_queries: list[str] = []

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
                called_queries.append(query)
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
        model = _make_knowledge_tool_probe_model("痞满证候")
        bundle = ModelBundle(consultation_model=model, convergence_model=model, report_model=model)
        service = ConsultationService(model_bundle=bundle, retrieval_service=custom_service)

        async def _run():
            acc = await sync_to_async(Account.objects.create_user)()
            session, lock_token, _, _ = await service.acquire_turn_session(
                account=acc,
                initial_skill="inquire-tree",
            )
            chunks = [
                c
                async for c in service.stream_turn(
                    account=acc,
                    session=session,
                    lock_token=lock_token,
                    user_message="痞满证候",
                )
            ]
            return _parse_sse_frames(chunks)

        events = asyncio.run(_run())
        self.assertEqual(called_queries, ["痞满证候"])
        all_sse_payload = "\n".join(json.dumps(p, ensure_ascii=False) for _, p in events)
        self.assertNotIn("future_hybrid_rag_stub", all_sse_payload)
