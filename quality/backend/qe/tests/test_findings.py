"""Problem records: diagnosis preview and confirmation, review flow, case drafts and case approval."""

import json
from unittest import mock

from django.test import override_settings

from qe import dataset, llm, storage
from qe.tests.support import (
    DOC_S1,
    REMOTE_LLM,
    FakeHerbLens,
    QualityTestCase,
    knowledge_event,
    make_case,
    outcome_event,
    search_event,
)

S1 = "kn-piman-s1-syndromes"
GOOD_DIAGNOSIS = {
    "layer": "evidence_delivery",
    "problem_type": "insufficient_content",
    "summary": "组合条件只在正文中，未交给模型",
    "evidence": [{"ref": "ev-1", "observation": "摘录只含证候条目"}],
    "root_cause_hypotheses": [{"hypothesis": "摘录只取一个段落", "verification": "用相同查询调用检索，查看摘录"}],
    "suggestions": [{"action": "摘录覆盖组合条件段落", "expected_effect": "相关案例由部分通过变为通过"}],
    "uncertainty": "未见模型最终回答",
    "extra_key_from_model": "ignored",
}


class FindingTestCase(QualityTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_traces(
            [
                search_event("tr-real", phase="inquiry", data_class="real", consultation_seq=1),
                outcome_event("tr-real-s3", data_class="real", consultation_seq=1),
                search_event("tr-syn", data_class="synthetic", session_ref="sess-b", query_hash="q-syn"),
                knowledge_event("tr-syn", "kn-piman-diff-pairs", session_ref="sess-b"),
            ]
        )
        self.herblens = FakeHerbLens(bodies={S1: "痞满七证正文", "kn-piman-diff-pairs": "鉴别正文"})
        override = override_settings(QUALITY_LLM=REMOTE_LLM)
        override.enable()
        self.addCleanup(override.disable)

    def diagnose(self, trace_id, answer=GOOD_DIAGNOSIS, **body):
        with mock.patch.object(llm, "chat_json", return_value=answer) as chat:
            status, data = self.post_json(f"/quality-api/traces/{trace_id}/diagnose/", body)
        return status, data, chat

    def manual(self, trace_id="tr-syn", **overrides):
        status, data = self.post_json(f"/quality-api/traces/{trace_id}/findings/", {**GOOD_DIAGNOSIS, **overrides})
        self.assertEqual(status, 200, data)
        return data["finding"]


class DiagnosisTests(FindingTestCase):
    def test_preview_lists_exactly_what_would_be_sent(self) -> None:
        status, preview = self.get_json("/quality-api/traces/tr-real/diagnosis-preview/")
        self.assertEqual(status, 200)
        self.assertTrue(preview["requires_confirmation"])
        payload = preview["payload"]
        self.assertEqual(payload["trace"]["data_class"], "real")
        self.assertNotIn("query", payload["trace"]["calls"][0]["request"])
        self.assertEqual([e["knowledge_id"] for e in payload["involved_entries_current"]], [S1])
        self.assertEqual(payload["involved_entries_current"][0]["current_content"], "痞满七证正文")
        self.assertEqual(len(payload["knowledge_catalog"]), 4)
        self.assertEqual(
            set(payload),
            {"trace", "signals", "evidence_restoration", "knowledge_catalog", "involved_entries_current"},
            "only the single turn, its signals, the catalog and involved entries are sent",
        )
        self.assertNotIn("tr-real-s3", json.dumps(payload))
        self.assertEqual(len(preview["payload_sha256"]), 64)

        _, synthetic = self.get_json("/quality-api/traces/tr-syn/diagnosis-preview/")
        self.assertFalse(synthetic["requires_confirmation"])
        with override_settings(QUALITY_LLM={**REMOTE_LLM, "provider": "ollama", "base_url": ""}):
            _, local = self.get_json("/quality-api/traces/tr-real/diagnosis-preview/")
        self.assertFalse(local["requires_confirmation"])

    def test_real_record_needs_confirmation_bound_to_payload(self) -> None:
        status, body, chat = self.diagnose("tr-real")
        self.assertEqual((status, body["error"]), (409, "conflict"))
        chat.assert_not_called()
        status, body, chat = self.diagnose("tr-real", confirm_payload_sha256="0" * 64)
        self.assertEqual(status, 409)
        chat.assert_not_called()

        _, preview = self.get_json("/quality-api/traces/tr-real/diagnosis-preview/")
        status, body, chat = self.diagnose("tr-real", confirm_payload_sha256=preview["payload_sha256"])
        self.assertEqual(status, 200, body)
        self.assertEqual(json.loads(chat.call_args.args[1]), preview["payload"])
        self.assertEqual(chat.call_args.kwargs["purpose"], "diagnosis")
        finding = body["finding"]
        self.assertEqual((finding["status"], finding["source"]), ("pending_review", "ai"))
        self.assertTrue(finding["analysis"]["confirmed_remote_send"])
        self.assertNotIn("extra_key_from_model", finding["diagnosis"])
        self.assertEqual(finding["trace_snapshot"]["trace_id"], "tr-real")

    def test_synthetic_record_goes_without_confirmation(self) -> None:
        status, body, chat = self.diagnose("tr-syn")
        self.assertEqual(status, 200)
        self.assertFalse(body["finding"]["analysis"]["confirmed_remote_send"])

    def test_invalid_model_output_is_rejected_and_not_saved(self) -> None:
        status, body, _ = self.diagnose("tr-syn", answer={**GOOD_DIAGNOSIS, "problem_type": "made_up"})
        self.assertEqual((status, body["error"]), (502, "llm_error"))
        self.assertEqual(storage.list_objects("findings"), [])

    def test_unconfigured_model_points_to_manual_records(self) -> None:
        with override_settings(QUALITY_LLM={**REMOTE_LLM, "base_url": "", "model": ""}):
            status, body, _ = self.diagnose("tr-syn")
        self.assertEqual(status, 400)
        self.assertIn("手动", body["message"])


class ReviewFlowTests(FindingTestCase):
    def test_manual_record_validation(self) -> None:
        status, body = self.post_json(
            "/quality-api/traces/tr-syn/findings/", {**GOOD_DIAGNOSIS, "layer": "citation"}
        )
        self.assertEqual(status, 400)
        status, _ = self.post_json("/quality-api/traces/tr-none/findings/", GOOD_DIAGNOSIS)
        self.assertEqual(status, 404)

    def test_adopt_resolve_and_illegal_transitions(self) -> None:
        finding = self.manual()
        fid = finding["finding_id"]
        status, body = self.post_json(f"/quality-api/findings/{fid}/resolve/", {"status": "resolved"})
        self.assertEqual(status, 409, "a record must be adopted before it can be resolved")
        status, body = self.post_json(f"/quality-api/findings/{fid}/review/", {"decision": "adopted", "comment": "属实"})
        self.assertEqual(body["finding"]["status"], "badcase_open")
        self.assertEqual(body["finding"]["review"]["final"]["problem_type"], "insufficient_content")
        status, body = self.post_json(f"/quality-api/findings/{fid}/review/", {"decision": "rejected"})
        self.assertEqual(status, 409)
        status, body = self.post_json(f"/quality-api/findings/{fid}/resolve/", {"status": "resolved", "run_id": "run-none"})
        self.assertEqual(status, 404)
        storage.save_object("runs", "run-fixed", {"run_id": "run-fixed", "status": "completed"})
        status, body = self.post_json(
            f"/quality-api/findings/{fid}/resolve/", {"status": "resolved", "note": "摘录已修复", "run_id": "run-fixed"}
        )
        self.assertEqual(body["finding"]["status"], "resolved")
        self.assertEqual(body["finding"]["resolution"]["run_id"], "run-fixed")
        self.assertEqual([h["action"] for h in body["finding"]["history"]], ["created", "review", "resolve"])

    def test_adopt_with_changes_and_reject(self) -> None:
        fid = self.manual()["finding_id"]
        status, _ = self.post_json(f"/quality-api/findings/{fid}/review/", {"decision": "adopted_with_changes"})
        self.assertEqual(status, 400)
        changed = {**GOOD_DIAGNOSIS, "layer": "knowledge_base", "problem_type": "curation_boundary", "summary": "条目切分不当"}
        status, body = self.post_json(
            f"/quality-api/findings/{fid}/review/", {"decision": "adopted_with_changes", "final": changed}
        )
        self.assertEqual(body["finding"]["review"]["final"]["layer"], "knowledge_base")
        self.assertEqual(body["finding"]["diagnosis"]["layer"], "evidence_delivery", "original diagnosis is kept")

        other = self.manual(summary="误报")["finding_id"]
        _, body = self.post_json(f"/quality-api/findings/{other}/review/", {"decision": "rejected", "comment": "无问题"})
        self.assertEqual(body["finding"]["status"], "rejected")

        _, listing = self.get_json("/quality-api/findings/?status=badcase_open")
        self.assertEqual([f["summary"] for f in listing["findings"]], ["条目切分不当"])
        self.assertIn("evidence_delivery", listing["taxonomy"])
        _, traces_list = self.get_json("/quality-api/traces/")
        statuses = {t["trace_id"]: sorted(t["finding_statuses"]) for t in traces_list["traces"]}
        self.assertEqual(statuses["tr-syn"], ["badcase_open", "rejected"])


class CurationTests(FindingTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_dataset([make_case("c-existing", "q", review="pending")])

    def badcase(self, trace_id: str) -> str:
        fid = self.manual(trace_id)["finding_id"]
        self.post_json(f"/quality-api/findings/{fid}/review/", {"decision": "adopted"})
        return fid

    def test_draft_requires_badcase_and_strips_real_queries(self) -> None:
        pending = self.manual("tr-real")["finding_id"]
        status, _ = self.post_json(f"/quality-api/findings/{pending}/draft/", {})
        self.assertEqual(status, 409)

        fid = self.badcase("tr-real")
        status, body = self.post_json(f"/quality-api/findings/{fid}/draft/", {})
        self.assertEqual(status, 200)
        draft = body["draft"]
        self.assertEqual(draft["case"]["request"]["query"], "")
        self.assertEqual(draft["case"]["acceptable_sources"], [S1])
        self.assertEqual(draft["case"]["origin"], {"kind": "badcase", "finding_id": fid, "note": draft["case"]["origin"]["note"]})
        self.assertTrue(draft["validation_errors"])
        _, again = self.post_json(f"/quality-api/findings/{fid}/draft/", {})
        self.assertEqual(again["draft"]["draft_id"], draft["draft_id"])

    def test_edit_and_promote_draft_into_dataset(self) -> None:
        fid = self.badcase("tr-syn")
        _, body = self.post_json(f"/quality-api/findings/{fid}/draft/", {})
        draft = body["draft"]
        self.assertEqual(draft["case"]["request"]["topics"], None)
        case = {
            **draft["case"],
            "request": {"query": "合成查询 组合条件", "topics": ["piman"], "limit": 3},
            "evidence_points": [{"point_id": "rule", "description": "组合条件", "phrases": ["主症必备"], "required": True}],
        }
        status, body = self.post_json(f"/quality-api/drafts/{draft['draft_id']}/", {"case": case})
        self.assertEqual((status, body["draft"]["validation_errors"]), (200, []))

        status, body = self.post_json(f"/quality-api/drafts/{draft['draft_id']}/promote/", {})
        self.assertEqual(status, 400, "synthetic rewrite must be confirmed")
        sha_before = dataset.load_dataset()["sha256"]
        status, body = self.post_json(
            f"/quality-api/drafts/{draft['draft_id']}/promote/", {"confirm_synthetic": True, "note": "已改写"}
        )
        self.assertEqual(status, 200, body)
        loaded = dataset.load_dataset()
        promoted = next(c for c in loaded["cases"] if c.case_id == case["case_id"])
        self.assertEqual(promoted.review.status, "approved")
        self.assertEqual(promoted.origin.finding_id, fid)
        self.assertNotEqual(loaded["sha256"], sha_before)
        _, detail = self.get_json(f"/quality-api/findings/{fid}/")
        self.assertEqual(detail["finding"]["case_id"], case["case_id"])
        status, _ = self.post_json(f"/quality-api/drafts/{draft['draft_id']}/promote/", {"confirm_synthetic": True})
        self.assertEqual(status, 409)
        status, _ = self.post_json(f"/quality-api/drafts/{draft['draft_id']}/", {"case": case})
        self.assertEqual(status, 409)

    def test_promote_refuses_invalid_or_duplicate_cases(self) -> None:
        fid = self.badcase("tr-syn")
        _, body = self.post_json(f"/quality-api/findings/{fid}/draft/", {})
        draft_id = body["draft"]["draft_id"]
        status, _ = self.post_json(f"/quality-api/drafts/{draft_id}/promote/", {"confirm_synthetic": True})
        self.assertEqual(status, 400)
        duplicate = {**make_case("c-existing", "q2"), "review": {"status": "pending", "reviewed_at": None, "note": ""}}
        self.post_json(f"/quality-api/drafts/{draft_id}/", {"case": duplicate})
        status, _ = self.post_json(f"/quality-api/drafts/{draft_id}/promote/", {"confirm_synthetic": True})
        self.assertEqual(status, 409)

    def test_case_approval_keeps_the_evaluation_hash(self) -> None:
        sha_before = dataset.load_dataset()["sha256"]
        status, _ = self.post_json("/quality-api/dataset/cases/c-existing/approve/", {})
        self.assertEqual(status, 400)
        status, body = self.post_json("/quality-api/dataset/cases/c-existing/approve/", {"confirm_synthetic": True})
        self.assertEqual(status, 200)
        self.assertEqual(body["case"]["review"]["status"], "approved")
        self.assertEqual(dataset.load_dataset()["sha256"], sha_before)
        status, _ = self.post_json("/quality-api/dataset/cases/c-existing/approve/", {"confirm_synthetic": True})
        self.assertEqual(status, 409)
        status, _ = self.post_json("/quality-api/dataset/cases/c-missing/approve/", {"confirm_synthetic": True})
        self.assertEqual(status, 404)
