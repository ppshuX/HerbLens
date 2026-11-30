"""Evidence judging, evaluation runs, baselines and run comparison."""

import json
import os
from unittest import mock

from django.test import override_settings

from qe import dataset, evaluation, llm, storage
from qe.tests.support import REMOTE_LLM, FakeHerbLens, QualityTestCase, fake_meta, make_case

S1 = "kn-piman-s1-syndromes"
DIFF = "kn-piman-diff-pairs"
FD = "kn-piman-fd-version-diff"
RULE_TEXT = "**原文统一组合条件**：“主症必备，加次症 2 项，参考舌脉，即可诊断。”"
SYNDROME_TEXT = "### 4. 脾胃湿热证\n- **次症**：烧心反酸、恶心欲呕\n- **参考舌脉**：苔黄厚腻；脉滑数"
S1_BODY = f"{RULE_TEXT}\n\n{SYNDROME_TEXT}"


def hit(kid, excerpt, content=None):
    return {"knowledge_id": kid, "excerpt": excerpt, "content": content if content is not None else excerpt}


class DatasetTests(QualityTestCase):
    def test_valid_cases_load_and_hash_tracks_content(self) -> None:
        self.write_dataset([make_case("c-one", "q1"), make_case("c-gap", "q2", expectation="empty")])
        first = dataset.load_dataset()
        self.assertEqual([c.case_id for c in first["cases"]], ["c-gap", "c-one"])
        self.assertEqual(first["errors"], [])
        self.write_dataset([make_case("c-one", "q1 changed"), make_case("c-gap", "q2", expectation="empty")])
        self.assertNotEqual(dataset.load_dataset()["sha256"], first["sha256"])

    def test_invalid_cases_are_reported_not_dropped_silently(self) -> None:
        no_required = make_case("c-optional", "q", points=[("p1", ["x"], False)])
        gap_with_points = make_case("c-gap", "q", expectation="empty")
        gap_with_points["evidence_points"] = [{"point_id": "p1", "description": "xx", "phrases": ["x"]}]
        unknown_field = make_case("c-extra", "q")
        unknown_field["surprise"] = True
        self.write_dataset([make_case("c-ok", "q"), no_required, gap_with_points, unknown_field])
        (self.dataset_dir / "cases" / "wrong-name.json").write_text(
            json.dumps(make_case("c-other", "q")), encoding="utf-8"
        )
        loaded = dataset.load_dataset()
        self.assertEqual([c.case_id for c in loaded["cases"]], ["c-ok"])
        self.assertEqual(
            sorted(e["file"] for e in loaded["errors"]),
            ["c-extra.json", "c-gap.json", "c-optional.json", "wrong-name.json"],
        )

    def test_repository_dataset_is_valid(self) -> None:
        from django.conf import settings

        loaded = dataset.load_dataset(settings.QUALITY_ROOT / "datasets" / "stage3-evidence")
        self.assertEqual(loaded["errors"], [])
        self.assertGreaterEqual(len(loaded["cases"]), 10)
        self.assertLessEqual(len(loaded["cases"]), 20)
        self.assertTrue(any(c.expectation == "empty" for c in loaded["cases"]))


class RuleJudgingTests(QualityTestCase):
    def judge(self, case_dict, hits, bodies=None):
        case = dataset.EvalCase.model_validate(case_dict)
        points = evaluation.rule_points(case, hits, bodies or {})
        return points, evaluation.verdict(case, points, hits, "rule_status")

    def test_delivered_body_only_and_formatting_insensitive_matching(self) -> None:
        case = make_case("c-1", "q", points=[("rule", ["主症必备，加次症 2 项"], True), ("tongue", ["苔黄厚腻；脉滑数"], True)])
        points, verdict = self.judge(case, [hit(S1, SYNDROME_TEXT, S1_BODY)])
        status = {p["point_id"]: p["rule_status"] for p in points}
        self.assertEqual(status, {"rule": "body_only", "tongue": "delivered"})
        self.assertEqual(verdict, "partial")
        points, verdict = self.judge(case, [hit(S1, S1_BODY)])
        self.assertEqual(verdict, "pass", "bold marks and spaces must not block a match")

    def test_only_acceptable_sources_count(self) -> None:
        case = make_case("c-1", "q", points=[("rule", ["主症必备"], True)])
        points, verdict = self.judge(case, [hit(DIFF, RULE_TEXT)])
        self.assertEqual(points[0]["rule_status"], "missing")
        self.assertEqual(verdict, "fail")

    def test_optional_points_do_not_change_the_verdict(self) -> None:
        case = make_case("c-1", "q", points=[("rule", ["主症必备"], True), ("extra", ["不存在的说法"], False)])
        _, verdict = self.judge(case, [hit(S1, RULE_TEXT)])
        self.assertEqual(verdict, "pass")

    def test_missing_reason_separates_not_retrieved_from_absent(self) -> None:
        case = make_case(
            "c-1", "q", sources=[S1, FD], points=[("rule", ["主症必备"], True), ("nowhere", ["完全不存在"], True)]
        )
        points, verdict = self.judge(case, [hit(FD, "无关摘录")], bodies={S1: S1_BODY, FD: "无关正文"})
        reasons = {p["point_id"]: p["missing_reason"] for p in points}
        self.assertEqual(reasons, {"rule": "not_retrieved", "nowhere": "not_found_literally"})
        self.assertEqual(verdict, "fail")
        points, _ = self.judge(case, [], bodies={S1: None})
        self.assertEqual(points[0]["missing_reason"], "unknown")

    def test_knowledge_gap_passes_only_when_empty(self) -> None:
        gap = make_case("g-1", "q", expectation="empty")
        self.assertEqual(self.judge(gap, [])[1], "pass")
        self.assertEqual(self.judge(gap, [hit(S1, "x")])[1], "fail")


class AiJudgingTests(QualityTestCase):
    def setUp(self) -> None:
        super().setUp()
        override = override_settings(QUALITY_LLM=REMOTE_LLM)
        override.enable()
        self.addCleanup(override.disable)
        self.case = dataset.EvalCase.model_validate(
            make_case("c-1", "q", points=[("rule", ["主症必备，加次症 2 项"], True), ("tongue", ["苔黄厚腻；脉滑数"], True)])
        )
        # The excerpt paraphrases the rule, so literal screening misses it.
        self.herblens = FakeHerbLens(
            search_results={"q": [hit(S1, "组合条件：主症一项必备，另需次症两项。\n" + SYNDROME_TEXT, S1_BODY)]}
        )

    def run_case(self, answer=None, error=None):
        side_effect = error if error else (lambda *a, **k: answer)
        with mock.patch.object(llm, "chat_json", side_effect=side_effect) as chat:
            result = evaluation.evaluate_case(self.case, self.herblens, True, {})
        return result, chat

    def test_verified_ai_judgment_overrides_literal_screening(self) -> None:
        answer = {
            "points": [
                {"point_id": "rule", "status": "delivered", "source": S1, "quote": "主症一项必备，另需次症两项", "reason": "语义等价"},
                {"point_id": "tongue", "status": "delivered", "source": S1, "quote": "苔黄厚腻；脉滑数", "reason": "原文"},
            ]
        }
        result, chat = self.run_case(answer)
        self.assertEqual((result["rule_verdict"], result["verdict"], result["judge"]), ("partial", "pass", "ai"))
        self.assertFalse(result["screening_only"])
        sent = json.loads(chat.call_args.args[1])
        self.assertEqual([s["knowledge_id"] for s in sent["sources"]], [S1])
        self.assertEqual(chat.call_args.kwargs["purpose"], "evaluation")

    def test_unverifiable_quote_falls_back_to_screening(self) -> None:
        answer = {
            "points": [
                {"point_id": "rule", "status": "delivered", "source": S1, "quote": "模型编造的引用", "reason": ""},
                {"point_id": "tongue", "status": "delivered", "source": S1, "quote": "苔黄厚腻", "reason": ""},
            ]
        }
        result, _ = self.run_case(answer)
        rule = next(p for p in result["points"] if p["point_id"] == "rule")
        self.assertFalse(rule["ai_verified"])
        self.assertTrue(rule["fallback_to_rule"])
        self.assertEqual(rule["status"], "body_only")
        self.assertEqual(result["verdict"], "partial")
        self.assertTrue(result["screening_only"])

    def test_body_only_quote_must_come_from_the_body(self) -> None:
        answer = {
            "points": [
                {"point_id": "rule", "status": "body_only", "source": S1, "quote": "主症必备，加次症 2 项", "reason": ""},
                {"point_id": "tongue", "status": "missing", "source": None, "quote": "", "reason": ""},
            ]
        }
        result, _ = self.run_case(answer)
        statuses = {p["point_id"]: p["status"] for p in result["points"]}
        self.assertEqual(statuses, {"rule": "body_only", "tongue": "missing"})
        self.assertEqual(result["verdict"], "partial")

    def test_model_failure_keeps_screening_result(self) -> None:
        result, _ = self.run_case(error=llm.LLMError("boom"))
        self.assertEqual((result["judge"], result["verdict"]), ("rule", "partial"))
        self.assertEqual(result["ai_error"], "boom")
        self.assertTrue(result["screening_only"])


class RunApiTests(QualityTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_dataset(
            [
                make_case("c-pass", "q-pass", points=[("rule", ["主症必备"], True)]),
                make_case("c-partial", "q-partial", points=[("rule", ["主症必备"], True)]),
                make_case("c-fail", "q-fail", points=[("rule", ["主症必备"], True)], review="pending"),
                make_case("c-gap", "q-gap", expectation="empty"),
            ]
        )
        self.herblens = FakeHerbLens(
            search_results={
                "q-pass": [hit(S1, RULE_TEXT)],
                "q-partial": [hit(S1, SYNDROME_TEXT, S1_BODY)],
                "q-fail": [hit(DIFF, RULE_TEXT)],
            },
            bodies={S1: S1_BODY},
        )

    def start(self, **body):
        return self.post_json("/quality-api/runs/", body)

    def test_run_records_environment_results_and_summary(self) -> None:
        status, created = self.start(label="初始基线", question="阶段 3 证据能否交给模型", hypothesis="组合条件只在正文中")
        self.assertEqual(status, 200)
        _, detail = self.get_json(f"/quality-api/runs/{created['run_id']}/")
        run = detail["run"]
        self.assertEqual(run["status"], "completed")
        self.assertEqual(run["experiment"]["question"], "阶段 3 证据能否交给模型")
        self.assertEqual(run["environment"]["git_commit"], "abc1234")
        self.assertIsNone(run["environment"]["embedding_model"])
        self.assertEqual(run["environment"]["knowledge_fingerprint"], "kn-fp")
        self.assertEqual(run["dataset"]["case_count"], 4)
        self.assertEqual(len(run["dataset"]["sha256"]), 64)
        self.assertEqual(run["judge"], {"version": evaluation.JUDGE_VERSION, "mode": "rule", "model": None})
        verdicts = {r["case_id"]: r["verdict"] for r in run["results"]}
        self.assertEqual(verdicts, {"c-fail": "fail", "c-gap": "pass", "c-partial": "partial", "c-pass": "pass"})
        summary = run["summary"]
        self.assertEqual((summary["pass"], summary["partial"], summary["fail"], summary["error"]), (2, 1, 1, 0))
        self.assertEqual(summary["screening_only"], 3)
        self.assertEqual(summary["unreviewed_cases"], 1)
        self.assertEqual(summary["aux"]["noise_rate"], round(1 / 3, 3))
        self.assertEqual(self.herblens.search_calls[0]["include_content"], True)

        _, listing = self.get_json("/quality-api/runs/")
        self.assertEqual([r["run_id"] for r in listing["runs"]], [created["run_id"]])
        self.assertNotIn("results", listing["runs"][0])

    def test_infrastructure_errors_are_counted_separately(self) -> None:
        self.herblens.failing_queries = {"q-pass"}
        _, created = self.start()
        run = storage.load_object("runs", created["run_id"])
        self.assertEqual(run["summary"]["error"], 1)
        self.assertEqual(run["summary"]["fail"], 1)

    def test_stale_server_requires_explicit_override(self) -> None:
        meta = fake_meta()
        meta["code"]["server_matches_disk"] = False
        self.herblens._meta = meta
        status, body = self.start()
        self.assertEqual((status, body["error"]), (409, "conflict"))
        status, created = self.start(allow_stale=True)
        self.assertEqual(status, 200)
        run = storage.load_object("runs", created["run_id"])
        self.assertTrue(run["stale_server_allowed"])
        self.assertTrue(any("修改前" in w for w in run["warnings"]))

    def test_preflight_errors(self) -> None:
        status, body = self.start(use_ai=True)
        self.assertEqual((status, body["error"]), (400, "invalid_request"))
        status, body = self.start(case_ids=["c-unknown"])
        self.assertEqual(status, 400)
        status, body = self.start(unexpected=1)
        self.assertEqual(status, 400)
        self.herblens = FakeHerbLens(unavailable=True)
        status, body = self.start()
        self.assertEqual((status, body["error"]), (503, "herblens_unavailable"))
        (self.dataset_dir / "cases" / "c-broken.json").write_text("{", encoding="utf-8")
        status, body = self.start()
        self.assertEqual(status, 400)
        self.assertEqual(storage.list_objects("runs"), [])

    def test_baseline_is_used_by_later_runs(self) -> None:
        _, first = self.start(label="基线")
        status, body = self.post_json(f"/quality-api/runs/{first['run_id']}/baseline/", {})
        self.assertEqual((status, body["baseline_run_id"]), (200, first["run_id"]))
        _, second = self.start(label="实验")
        run = storage.load_object("runs", second["run_id"])
        self.assertEqual(run["experiment"]["baseline_run_id"], first["run_id"])

    def test_interrupted_runs_are_marked(self) -> None:
        storage.save_object(
            "runs", "run-stuck", {"run_id": "run-stuck", "status": "running", "dataset": {}, "environment": {}}
        )
        _, detail = self.get_json("/quality-api/runs/run-stuck/")
        self.assertEqual(detail["run"]["status"], "interrupted")
        status, body = self.post_json("/quality-api/runs/run-stuck/baseline/", {})
        self.assertEqual(status, 409)

    def test_compare_reports_case_and_hit_changes(self) -> None:
        _, base = self.start(label="基线")
        self.herblens.search_results["q-partial"] = [hit(S1, RULE_TEXT)]
        self.herblens.search_results["q-pass"] = [hit(DIFF, "噪音"), hit(S1, SYNDROME_TEXT, S1_BODY)]
        meta = fake_meta()
        meta["knowledge"]["fingerprint"] = "kn-fp-2"
        self.herblens._meta = meta
        _, target = self.start(label="实验")
        status, cmp = self.get_json(f"/quality-api/runs/compare/?base={base['run_id']}&target={target['run_id']}")
        self.assertEqual(status, 200)
        self.assertEqual(cmp["counts"]["improved"], 1)
        self.assertEqual(cmp["counts"]["regressed"], 1)
        self.assertEqual(cmp["counts"]["unchanged"], 2)
        by_id = {c["case_id"]: c for c in cmp["cases"]}
        self.assertEqual((by_id["c-pass"]["before"], by_id["c-pass"]["after"]), ("pass", "partial"))
        self.assertEqual(by_id["c-pass"]["hits_after"], [DIFF, S1])
        self.assertTrue(by_id["c-pass"]["hits_changed"])
        self.assertEqual(by_id["c-pass"]["point_changes"][0]["before"], "delivered")
        self.assertEqual(cmp["environment_diff"]["knowledge_fingerprint"], {"before": "kn-fp", "after": "kn-fp-2"})
        self.assertEqual(cmp["warnings"], [])

        self.write_dataset([make_case("c-pass", "q-pass edited")])
        _, third = self.start()
        _, cmp = self.get_json(f"/quality-api/runs/compare/?base={base['run_id']}&target={third['run_id']}")
        self.assertEqual(cmp["counts"]["removed"], 3)
        self.assertTrue(any("评测集" in w for w in cmp["warnings"]))

    def test_compare_requires_completed_runs(self) -> None:
        _, base = self.start()
        storage.save_object("runs", "run-broken", {"run_id": "run-broken", "status": "failed"})
        status, body = self.get_json(f"/quality-api/runs/compare/?base={base['run_id']}&target=run-broken")
        self.assertEqual((status, body["error"]), (409, "conflict"))

    def test_validation_errors_are_readable(self) -> None:
        status, body = self.start(label="x" * 100)
        self.assertEqual(status, 400)
        self.assertTrue(body["message"].startswith("label："), body["message"])
        self.assertNotIn("errors.pydantic.dev", body["message"])

    def test_windows_file_contention_neither_fails_nor_blocks_runs(self) -> None:
        real_replace = os.replace
        calls = {"n": 0}

        def flaky_replace(src, dst):
            calls["n"] += 1
            if calls["n"] % 3 == 0:  # a reader holds the file now and then
                raise PermissionError(5, "拒绝访问")
            return real_replace(src, dst)

        with mock.patch("qe.storage.os.replace", side_effect=flaky_replace), mock.patch("qe.storage.time.sleep"):
            status, created = self.start()
        self.assertEqual(status, 200)
        self.assertEqual(storage.load_object("runs", created["run_id"])["status"], "completed")

        run = {
            "run_id": "run-x",
            "results": [],
            "progress": {"done": 0, "total": 0},
            "environment": {},
            "warnings": [],
            "stale_server_allowed": False,
        }
        evaluation._active_runs.add("run-x")
        self.addCleanup(evaluation._active_runs.discard, "run-x")
        with mock.patch("qe.storage.save_object", side_effect=PermissionError(5, "拒绝访问")):
            with self.assertRaises(PermissionError):
                evaluation._execute(run, [], False)
        self.assertNotIn("run-x", evaluation._active_runs, "the run slot must be released even if saving fails")


class LlmClientTests(QualityTestCase):
    def test_daily_budget_is_enforced(self) -> None:
        with override_settings(QUALITY_LLM=REMOTE_LLM):
            opener = mock.MagicMock()
            response = opener.open.return_value.__enter__.return_value
            response.read.return_value = json.dumps(
                {"choices": [{"message": {"content": '```json\n{"ok": true}\n```'}}]}
            ).encode("utf-8")
            with mock.patch("urllib.request.build_opener", return_value=opener):
                for _ in range(3):
                    self.assertEqual(llm.chat_json("s", "u", purpose="evaluation"), {"ok": True})
                with self.assertRaises(llm.LLMBudgetExceeded):
                    llm.chat_json("s", "u", purpose="evaluation")
            self.assertEqual(llm.status()["used_today"], 3)
            sent = json.loads(opener.open.call_args.args[0].data.decode("utf-8"))
            self.assertEqual(sent["model"], "judge-model")
            self.assertEqual(sent["temperature"], 0)

    def test_truncated_output_is_reported_as_truncation(self) -> None:
        with override_settings(QUALITY_LLM=REMOTE_LLM):
            opener = mock.MagicMock()
            response = opener.open.return_value.__enter__.return_value
            response.read.return_value = json.dumps(
                {
                    "choices": [{"message": {"content": ""}, "finish_reason": "length"}],
                    "usage": {"completion_tokens_details": {"reasoning_tokens": 4096}},
                }
            ).encode("utf-8")
            with mock.patch("urllib.request.build_opener", return_value=opener):
                with self.assertRaisesRegex(llm.LLMError, "QUALITY_LLM_MAX_TOKENS") as caught:
                    llm.chat_json("s", "u", purpose="diagnosis")
            self.assertIn("推理占用 4096", str(caught.exception))
            self.assertEqual(llm.status()["used_today"], 1)

    def test_configuration_and_locality(self) -> None:
        self.assertFalse(llm.configured())
        with override_settings(QUALITY_LLM={**REMOTE_LLM, "provider": "ollama", "base_url": "", "api_key": ""}):
            self.assertTrue(llm.configured())
            self.assertTrue(llm.is_local())
        with override_settings(QUALITY_LLM=REMOTE_LLM):
            self.assertFalse(llm.is_local())
        with override_settings(QUALITY_LLM={**REMOTE_LLM, "base_url": "http://127.0.0.2:9000/v1"}):
            self.assertTrue(llm.is_local())
        with self.assertRaises(llm.LLMUnavailable):
            llm.chat_json("s", "u", purpose="evaluation")

    def test_json_extraction(self) -> None:
        self.assertEqual(llm.parse_json_object('说明文字 {"a": 1} 结尾'), {"a": 1})
        with self.assertRaises(llm.LLMError):
            llm.parse_json_object("[1, 2]")
