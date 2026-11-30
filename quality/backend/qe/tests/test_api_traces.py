"""/quality-api/ status and trace endpoints."""

from qe.tests.support import FakeHerbLens, QualityTestCase, fake_meta, knowledge_event, outcome_event, search_event, sha


class StatusApiTests(QualityTestCase):
    def test_status_reports_herblens_versions(self) -> None:
        status, body = self.get_json("/quality-api/status/")
        self.assertEqual(status, 200)
        self.assertTrue(body["herblens"]["reachable"])
        self.assertEqual(body["herblens"]["backend"], "mvp_keyword")
        self.assertIsNone(body["herblens"]["embedding_model"])
        self.assertTrue(body["herblens"]["code"]["server_matches_disk"])
        self.assertEqual(body["herblens"]["knowledge"], {"fingerprint": "kn-fp", "eligible_count": 4})
        self.assertFalse(body["trace_dir_exists"])

    def test_status_still_answers_when_herblens_is_down(self) -> None:
        self.herblens = FakeHerbLens(unavailable=True)
        status, body = self.get_json("/quality-api/status/")
        self.assertEqual(status, 200)
        self.assertFalse(body["herblens"]["reachable"])
        self.assertIn("无法连接", body["herblens"]["message"])

    def test_write_method_on_read_endpoint_is_rejected(self) -> None:
        status, body = self.post_json("/quality-api/status/", {})
        self.assertEqual((status, body["error"]), (405, "method_not_allowed"))


class TraceApiTests(QualityTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.write_traces(
            [
                search_event("tr-inquiry", phase="inquiry", ts="2026-11-30T09:00:00.000+08:00"),
                search_event("tr-stage3", ts="2026-11-30T10:00:00.000+08:00"),
                knowledge_event("tr-stage3", "kn-piman-s1-syndromes", ts="2026-11-30T10:00:01.000+08:00"),
                outcome_event("tr-stage3", dropped=["伪造出处（2099）"], ts="2026-11-30T10:00:02.000+08:00"),
            ],
            extra="broken line\n",
        )

    def test_list_summarizes_and_filters(self) -> None:
        status, body = self.get_json("/quality-api/traces/")
        self.assertEqual(status, 200)
        self.assertEqual(body["total"], 2)
        self.assertEqual(body["malformed_lines"], 1)
        first = body["traces"][0]
        self.assertEqual(first["trace_id"], "tr-stage3")
        self.assertEqual(first["tool_counts"], {"search_shared_knowledge": 1, "get_knowledge": 1})
        self.assertEqual(first["signals"], ["CITATION_DROPPED"])
        self.assertIn("CITATION_DROPPED", body["signal_definitions"])

        _, by_phase = self.get_json("/quality-api/traces/?phase=inquiry")
        self.assertEqual([t["trace_id"] for t in by_phase["traces"]], ["tr-inquiry"])
        _, by_signal = self.get_json("/quality-api/traces/?signal=CITATION_DROPPED")
        self.assertEqual([t["trace_id"] for t in by_signal["traces"]], ["tr-stage3"])

    def test_list_flags_and_filters_knowledge_changes(self) -> None:
        fingerprints = {"kn-piman-s1-syndromes": sha("kn-piman-s1-syndromes", "edited")}
        self.herblens = FakeHerbLens(meta=fake_meta(fingerprints))
        _, body = self.get_json("/quality-api/traces/?signal=KNOWLEDGE_CHANGED")
        self.assertTrue(body["knowledge_available"])
        self.assertEqual({t["trace_id"] for t in body["traces"]}, {"tr-inquiry", "tr-stage3"})

        self.herblens = FakeHerbLens(unavailable=True)
        status, body = self.get_json("/quality-api/traces/")
        self.assertEqual((status, body["total"], body["knowledge_available"]), (200, 2, False))

    def test_detail_restores_evidence_against_current_knowledge(self) -> None:
        fingerprints = {"kn-piman-s1-syndromes": sha("kn-piman-s1-syndromes", "edited")}
        self.herblens = FakeHerbLens(meta=fake_meta(fingerprints))
        status, body = self.get_json("/quality-api/traces/tr-stage3/")
        self.assertEqual(status, 200)
        self.assertTrue(body["knowledge_available"])
        self.assertEqual(len(body["bundle"]["calls"]), 2)
        self.assertEqual({e["current"] for e in body["evidence"]}, {"changed"})
        self.assertIn("KNOWLEDGE_CHANGED", {s["code"] for s in body["signals"]})

    def test_detail_without_herblens_marks_restoration_unknown(self) -> None:
        self.herblens = FakeHerbLens(unavailable=True)
        status, body = self.get_json("/quality-api/traces/tr-stage3/")
        self.assertEqual(status, 200)
        self.assertFalse(body["knowledge_available"])
        self.assertIn("无法连接", body["meta_error"])
        self.assertEqual({e["current"] for e in body["evidence"]}, {"unknown"})

    def test_detail_rejects_bad_and_unknown_ids(self) -> None:
        status, body = self.get_json("/quality-api/traces/tr.bad!/")
        self.assertEqual((status, body["error"]), (400, "invalid_request"))
        status, body = self.get_json("/quality-api/traces/tr-none/")
        self.assertEqual((status, body["error"]), (404, "not_found"))
