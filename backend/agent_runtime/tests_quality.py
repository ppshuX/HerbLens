"""Tests for Quality retrieval traces, retrieval diagnostics and the local internal API.

Covers: formal-mode trace events and stage tagging, data-class minimization, the convergence
outcome record, temporary mode and switches producing no records, failure isolation, retention,
backend diagnostics, and the internal API access guard and parity with the real service.
"""

from __future__ import annotations

import asyncio
import json
import tempfile
from datetime import timedelta
from pathlib import Path
from typing import Any

from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from agent_runtime.conversation_service import override_runtime_dependencies
from agent_runtime.knowledge_retrieval import search_knowledge
from agent_runtime.model_provider import ModelBundle
from agent_runtime.retrieval_trace import _prune_old_files, fingerprint
from agent_runtime.schemas import ConvergenceAssessment
from agent_runtime.temporary_service import TemporaryChatService, validate_temporary_request_body
from agent_runtime.tests_runtime import (
    _create_session_via_api,
    _make_authed_client,
    _make_branching_consultation_model,
    _make_convergence_model,
    _make_report_model,
    _read_sse_response,
)
from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data
from knowledge.models import KnowledgeEntry

TOKEN = "local-quality-token"
REPORT_TURNS = (
    {"message": "近两周饭后胃胀，想做一次中医问诊"},
    {"message": "A，有点口苦，大便黏滞不爽，吃油腻后更明显"},
    {"message": "平时偏怕热，大便一天一次偏黏，没注意舌苔，请生成报告", "generate_report": True},
)


def _read_events(trace_dir: Path) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for path in sorted(trace_dir.glob("*.jsonl")):
        events.extend(json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip())
    return events


def _searching_convergence_model() -> FunctionModel:
    """Stage 3 model that searches once before answering with no adopted references."""

    def fn(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        returned = [
            p for m in messages if isinstance(m, ModelRequest) for p in m.parts if isinstance(p, ToolReturnPart)
        ]
        if not returned:
            return ModelResponse(
                parts=[
                    ToolCallPart(
                        tool_name="search_shared_knowledge",
                        args={"query": "脾胃湿热证 主症 次症 舌脉", "topics": ["piman"]},
                    )
                ]
            )
        assessment = ConvergenceAssessment(
            decision="limited_convergence",
            convergence_mode="有限收束",
            comprehensive_analysis="测试：阶段 3 检索后不采信出处。",
            tendency_conclusion="暂不能形成可靠倾向。",
        )
        return ModelResponse(parts=[ToolCallPart(tool_name=info.output_tools[0].name, args=assessment.model_dump())])

    return FunctionModel(fn)


class RetrievalTraceTests(TransactionTestCase):
    def setUp(self) -> None:
        seed_piman_pilot_data()

    def _run_formal(self, turns, *, convergence_model: FunctionModel | None = None) -> list[list[tuple[str, dict]]]:
        bundle = ModelBundle(
            consultation_model=_make_branching_consultation_model(),
            convergence_model=convergence_model or _make_convergence_model(),
            report_model=_make_report_model(),
        )

        async def _run():
            client, _ = await _make_authed_client("TraceRunner")
            outputs = []
            with override_runtime_dependencies(model_bundle=bundle):
                sid = await _create_session_via_api(client)
                for turn in turns:
                    resp = await client.post(
                        "/api/chat/stream/",
                        data=json.dumps({"session_id": sid, **turn}, ensure_ascii=False),
                        content_type="application/json",
                    )
                    self.assertEqual(resp.status_code, 200)
                    outputs.append(await _read_sse_response(resp))
            return outputs

        return asyncio.run(_run())

    def test_formal_consultation_records_minimized_events_and_convergence_outcome(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            DEBUG=True, RETRIEVAL_TRACE="", RETRIEVAL_TRACE_DIR=tmp, RETRIEVAL_TRACE_DATA_CLASS="real",
            QUALITY_API_TOKEN=TOKEN,
        ):
            outputs = self._run_formal(
                REPORT_TURNS, convergence_model=_make_convergence_model(fabricate_unconsulted_refs=True)
            )
            self.assertTrue(any(name == "report" for name, _ in outputs[-1]))
            events = _read_events(Path(tmp))
            raw = "".join(p.read_text(encoding="utf-8") for p in Path(tmp).glob("*.jsonl"))

            searches = [e for e in events if e.get("tool") == "search_shared_knowledge"]
            self.assertEqual(len(searches), 1)
            search = searches[0]
            self.assertEqual(search["phase"], "inquiry")
            self.assertEqual(search["consultation_seq"], 1)
            self.assertEqual(search["data_class"], "real")
            self.assertNotIn("query", search["request"])
            self.assertNotIn("domain_terms", search["processing"])
            self.assertGreater(search["request"]["query_chars"], 0)
            self.assertTrue(search["hits"])
            first_hit = search["hits"][0]
            self.assertTrue(first_hit["excerpt"])
            self.assertEqual(first_hit["excerpt_sha256"], fingerprint(first_hit["excerpt"]))
            self.assertTrue(first_hit["source_labels"])
            self.assertTrue(all("matched_terms" not in c for c in search["candidates"]))
            self.assertIn("hit", {c["outcome"] for c in search["candidates"]})
            self.assertTrue(search["citations_added"])

            documents = [e for e in events if e.get("tool") == "get_source_document"]
            self.assertEqual(len(documents), 1)
            self.assertTrue(documents[0]["result"]["found"])
            self.assertFalse(documents[0]["result"]["local_text_returned"])

            outcomes = [e for e in events if e["event"] == "convergence.outcome"]
            self.assertEqual(len(outcomes), 1)
            outcome = outcomes[0]
            self.assertEqual(outcome["phase"], "convergence")
            self.assertEqual(outcome["session_ref"], search["session_ref"])
            self.assertNotEqual(outcome["trace_id"], search["trace_id"])
            # A dropped citation is model free text: real records keep its shape, never its words.
            self.assertEqual(
                outcome["dropped_references"], [{"chars": len("从未查阅的伪造专家共识（2099）"), "doc_ids": [], "unknown_doc_id_count": 0}]
            )
            self.assertNotIn("model_references", outcome)
            self.assertEqual(outcome["model_reference_count"], len(outcome["grounded_references"]) + 1)
            self.assertTrue(outcome["grounded_references"])
            self.assertTrue(set(outcome["grounded_references"]) <= set(outcome["citations_after"]))
            self.assertTrue(outcome["citations_before"])
            self.assertTrue(all(set(d) == {"tendency_level"} for d in outcome["candidate_directions"]))

            # User messages, the model's syndrome conclusions and its raw citations never reach the file.
            for leaked in ("近两周饭后胃胀", "口苦，大便黏滞不爽", "饭后不适", "痰湿内阻 脾胃湿热 鉴别", "伪造专家共识"):
                self.assertNotIn(leaked, raw)

            # Trace fingerprints line up with the internal API so Quality can tell history from now.
            meta = self.client.get("/api/internal/quality/meta/", HTTP_X_HERBLENS_QUALITY_TOKEN=TOKEN).json()
            current = {e["knowledge_id"]: e["content_sha256"] for e in meta["knowledge"]["entries"]}
            self.assertEqual(first_hit["content_sha256"], current[first_hit["knowledge_id"]])

    def test_synthetic_class_records_query_terms_and_directions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            DEBUG=True, RETRIEVAL_TRACE_DIR=tmp, RETRIEVAL_TRACE_DATA_CLASS="synthetic"
        ):
            self._run_formal(REPORT_TURNS, convergence_model=_make_convergence_model(fabricate_unconsulted_refs=True))
            events = _read_events(Path(tmp))
            search = next(e for e in events if e.get("tool") == "search_shared_knowledge")
            self.assertEqual(search["data_class"], "synthetic")
            self.assertEqual(search["request"]["query"], "痰湿内阻 脾胃湿热 鉴别")
            self.assertIn("痰湿内阻", search["processing"]["domain_terms"])
            outcome = next(e for e in events if e["event"] == "convergence.outcome")
            direction = outcome["candidate_directions"][0]
            self.assertEqual(direction["name"], "脾胃湿热证")
            self.assertIn("饭后不适", direction["supporting_evidence"])
            self.assertIn("从未查阅的伪造专家共识（2099）", outcome["model_references"])
            self.assertEqual(outcome["dropped_references"][0]["text"], "从未查阅的伪造专家共识（2099）")

    def test_dropped_citation_keeps_only_known_document_ids(self) -> None:
        from agent_runtime.retrieval_trace import _dropped_reference

        known = {"doc-piman-consensus-2023"}
        ref = "痞满共识 · doc-piman-consensus-2023（经条目：患者口苦、便黏）；伪造 · doc-made-up-2099"
        item = _dropped_reference(ref, known, synthetic=False)
        self.assertEqual(item, {"chars": len(ref), "doc_ids": ["doc-piman-consensus-2023"], "unknown_doc_id_count": 1})

    def test_stage3_retrieval_is_tagged_as_convergence_phase(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, override_settings(DEBUG=True, RETRIEVAL_TRACE_DIR=tmp):
            self._run_formal(
                ({"message": "近两周饭后胃胀，请直接整理报告", "generate_report": True, "force_report": True},),
                convergence_model=_searching_convergence_model(),
            )
            events = _read_events(Path(tmp))
            stage3 = [e for e in events if e.get("tool") == "search_shared_knowledge" and e["phase"] == "convergence"]
            self.assertEqual(len(stage3), 1)
            outcome = next(e for e in events if e["event"] == "convergence.outcome")
            self.assertEqual(outcome["trace_id"], stage3[0]["trace_id"])
            self.assertTrue(outcome["no_grounded_reference"])
            self.assertGreater(len(outcome["citations_after"]), len(outcome["citations_before"]))

    def test_temporary_mode_never_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, override_settings(DEBUG=True, RETRIEVAL_TRACE_DIR=tmp):
            bundle = ModelBundle(
                consultation_model=_make_branching_consultation_model(),
                convergence_model=_make_convergence_model(),
                report_model=_make_report_model(),
            )
            validated = validate_temporary_request_body(
                {"message": "A，有点口苦，大便黏滞不爽", "start_skill": "inquire-tree"}
            )

            async def _run():
                with override_runtime_dependencies(model_bundle=bundle):
                    service = TemporaryChatService()
                    return [c async for c in service.stream_temporary_turn(validated_request=validated)]

            stream = b"".join(asyncio.run(_run())).decode("utf-8")
            self.assertIn("正在核对专业资料", stream)
            self.assertIn("event: done", stream)
            self.assertEqual(list(Path(tmp).glob("*")), [])

    def test_switches_disable_recording(self) -> None:
        for overrides in ({"DEBUG": False}, {"DEBUG": True, "RETRIEVAL_TRACE": "0"}):
            with self.subTest(overrides=overrides), tempfile.TemporaryDirectory() as tmp, override_settings(
                RETRIEVAL_TRACE_DIR=tmp, **overrides
            ):
                self._run_formal(REPORT_TURNS[:2])
                self.assertEqual(list(Path(tmp).glob("*")), [])

    def test_write_failure_never_breaks_the_turn(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            blocker = Path(tmp) / "not-a-directory"
            blocker.write_text("x", encoding="utf-8")
            with override_settings(DEBUG=True, RETRIEVAL_TRACE_DIR=str(blocker / "traces")):
                outputs = self._run_formal(REPORT_TURNS[:2])
            names = [name for name, _ in outputs[-1]]
            self.assertIn("done", names)
            self.assertNotIn("error", names)


class TraceRetentionTests(TestCase):
    def test_files_older_than_retention_are_pruned(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, override_settings(RETRIEVAL_TRACE_RETENTION_DAYS=30):
            today = timezone.localdate()
            old = Path(tmp) / f"{(today - timedelta(days=31)).isoformat()}.jsonl"
            kept = Path(tmp) / f"{(today - timedelta(days=30)).isoformat()}.jsonl"
            other = Path(tmp) / "notes.jsonl"
            for path in (old, kept, other):
                path.write_text("{}\n", encoding="utf-8")
            _prune_old_files(Path(tmp), today)
            self.assertFalse(old.exists())
            self.assertTrue(kept.exists())
            self.assertTrue(other.exists())


class RetrievalDiagnosticsTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        seed_piman_pilot_data()

    def test_candidates_record_hit_and_cut_by_limit(self) -> None:
        result = search_knowledge("痰湿内阻和脾胃湿热怎么鉴别？", limit=1)
        outcomes = {c["knowledge_id"]: c for c in result.diagnostics["candidates"]}
        self.assertEqual(outcomes[result.hits[0].knowledge_id]["outcome"], "hit")
        self.assertEqual(outcomes[result.hits[0].knowledge_id]["rank"], 1)
        self.assertIn("cut_by_limit", {c["outcome"] for c in outcomes.values()})
        self.assertIn("痰湿内阻", result.diagnostics["domain_terms"])

    def test_topic_filter_exclusions_and_gating_are_visible(self) -> None:
        filtered = search_knowledge("肝胃不和证 主症", topics=["functional-dyspepsia"])
        self.assertIn("kn-piman-s1-syndromes", filtered.diagnostics["excluded_by_filters"])

        out_of_domain = search_knowledge("不寐 入睡困难 心脾两虚和心肾不交怎么鉴别？")
        self.assertEqual(out_of_domain.hits, [])
        self.assertTrue(out_of_domain.diagnostics["candidates"])
        self.assertTrue(all(c["outcome"].startswith("gated_") for c in out_of_domain.diagnostics["candidates"]))


@override_settings(DEBUG=True, QUALITY_API_TOKEN=TOKEN)
class QualityInternalApiTests(TestCase):
    @classmethod
    def setUpTestData(cls) -> None:
        seed_piman_pilot_data()

    def _get(self, path: str, **extra):
        return self.client.get(path, HTTP_X_HERBLENS_QUALITY_TOKEN=TOKEN, **extra)

    def _search(self, payload: dict[str, Any], **extra):
        return self.client.post(
            "/api/internal/quality/retrieval/search/",
            data=json.dumps(payload, ensure_ascii=False),
            content_type="application/json",
            HTTP_X_HERBLENS_QUALITY_TOKEN=TOKEN,
            **extra,
        )

    def test_guard_answers_404_unless_fully_authorized(self) -> None:
        path = "/api/internal/quality/meta/"
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(path, HTTP_X_HERBLENS_QUALITY_TOKEN="wrong").status_code, 404)
        self.assertEqual(self.client.get(path, HTTP_X_HERBLENS_QUALITY_TOKEN="令牌").status_code, 404)
        self.assertEqual(self._get(path, REMOTE_ADDR="10.1.2.3").status_code, 404)
        with override_settings(DEBUG=False):
            self.assertEqual(self._get(path).status_code, 404)
        with override_settings(QUALITY_API_TOKEN=""):
            self.assertEqual(self.client.get(path, HTTP_X_HERBLENS_QUALITY_TOKEN="").status_code, 404)
        self.assertEqual(self._get(path).status_code, 200)

    def test_search_matches_the_real_service(self) -> None:
        query = "痰湿内阻和脾胃湿热怎么鉴别？"
        data = self._search({"query": query, "topics": ["piman"], "limit": 3}).json()
        expected = search_knowledge(query, topics=["piman"], limit=3)
        self.assertEqual(
            [(h["knowledge_id"], h["score"]) for h in data["result"]["hits"]],
            [(h.knowledge_id, h.internal_score) for h in expected.hits],
        )
        self.assertEqual(data["backend"], "mvp_keyword")
        self.assertEqual(data["diagnostics"]["candidates"], expected.diagnostics["candidates"])
        first = data["result"]["hits"][0]
        self.assertTrue(first["sources"][0]["label"].endswith(first["sources"][0]["doc_id"]))
        self.assertNotIn("content", first)
        self.assertIn("content", self._search({"query": query, "include_content": True}).json()["result"]["hits"][0])

    def test_search_validates_input_and_clamps_limit(self) -> None:
        self.assertEqual(self._search({"query": "痞满", "limit": 50}).json()["request"]["limit"], 5)
        self.assertEqual(self._search({"query": ""}).status_code, 400)
        # Only the search_shared_knowledge parameters are accepted; filters are not part of the tool.
        self.assertEqual(self._search({"query": "痞满", "filters": {"entry_type": "syndrome"}}).status_code, 400)
        self.assertEqual(self._search({"query": "痞满", "limit": "3"}).status_code, 400)

    def test_meta_and_knowledge_expose_versions_without_local_text(self) -> None:
        meta = self._get("/api/internal/quality/meta/").json()
        self.assertEqual(meta["backend"], "mvp_keyword")
        self.assertIsNone(meta["embedding_model"])
        self.assertTrue(meta["code"]["server_matches_disk"])
        self.assertGreaterEqual(meta["knowledge"]["eligible_count"], 4)
        self.assertEqual(meta["knowledge"]["fingerprint"], self._get("/api/internal/quality/meta/").json()["knowledge"]["fingerprint"])

        detail = self._get("/api/internal/quality/knowledge/kn-piman-s1-syndromes/").json()
        self.assertIn("主症必备，加次症 2 项", detail["content"])
        self.assertEqual(detail["content_sha256"], fingerprint(detail["content"]))
        missing = self._get("/api/internal/quality/knowledge/kn-not-exist/")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"], "knowledge_not_found")

        # Draft entries stay hidden exactly as in get_knowledge, whatever the query string says.
        KnowledgeEntry.objects.create(
            entry_id="kn-draft-probe",
            title="未核验草稿探针",
            markdown_path="knowledge/curated/piman/draft-probe.md",
            review_status=KnowledgeEntry.ReviewStatus.DRAFT,
            index_status=KnowledgeEntry.IndexStatus.NOT_INDEXED,
        )
        for suffix in ("", "?include_unverified=1"):
            self.assertEqual(self._get(f"/api/internal/quality/knowledge/kn-draft-probe/{suffix}").status_code, 404)
        self.assertNotIn("local_text", json.dumps(meta) + json.dumps(detail))
