"""Trace reading, per-turn grouping, suspicious signals and evidence restoration."""

from qe import traces
from qe.tests.support import (
    DOC_S1,
    DOC_S2,
    QualityTestCase,
    knowledge_event,
    label,
    outcome_event,
    search_event,
    sha,
)


def codes(bundle, current=None):
    return {s["code"] for s in traces.compute_signals(bundle, current)}


class ReadAndGroupTests(QualityTestCase):
    def test_missing_directory_yields_nothing(self) -> None:
        self.assertEqual(traces.load_bundles(), ([], 0))

    def test_groups_by_trace_and_counts_malformed_lines(self) -> None:
        self.write_traces(
            [
                search_event("tr-a", phase="inquiry", ts="2026-11-30T09:00:00.000+08:00"),
                search_event("tr-b", ts="2026-11-30T10:00:00.000+08:00"),
                outcome_event("tr-b", ts="2026-11-30T10:00:05.000+08:00"),
            ],
            extra='{"not": "a trace"}\nnot json\n',
        )
        bundles, malformed = traces.load_bundles()
        self.assertEqual(malformed, 2)
        self.assertEqual([b["trace_id"] for b in bundles], ["tr-b", "tr-a"])
        self.assertEqual(len(bundles[0]["calls"]), 1)
        self.assertIsNotNone(bundles[0]["outcome"])
        self.assertIsNone(bundles[1]["outcome"])

    def test_bundle_is_real_if_any_event_is_real(self) -> None:
        self.write_traces([search_event("tr-a"), search_event("tr-a", data_class="real")])
        bundles, _ = traces.load_bundles()
        self.assertEqual(bundles[0]["data_class"], "real")

    def test_related_traces_share_session_and_consultation(self) -> None:
        self.write_traces(
            [
                search_event("tr-1", phase="inquiry", consultation_seq=2),
                search_event("tr-2", consultation_seq=2),
                search_event("tr-3", consultation_seq=1),
                search_event("tr-4", consultation_seq=2, session_ref="sess-other"),
            ]
        )
        bundle = traces.find_bundle("tr-2")
        self.assertEqual([t["trace_id"] for t in bundle["related_traces"]], ["tr-1"])
        self.assertIsNone(traces.find_bundle("tr-missing"))


class SignalTests(QualityTestCase):
    def bundle(self, events):
        return traces.group_bundles(events)[0]

    def test_clean_stage3_turn_has_no_signals(self) -> None:
        bundle = self.bundle([search_event("t"), outcome_event("t")])
        self.assertEqual(codes(bundle), set())

    def test_stage3_without_retrieval_and_reference_without_body(self) -> None:
        bundle = self.bundle([outcome_event("t")])
        self.assertEqual(codes(bundle), {"STAGE3_NO_RETRIEVAL", "STAGE3_REFERENCE_WITHOUT_BODY"})

    def test_reference_counts_as_delivered_only_in_stage3(self) -> None:
        bundle = self.bundle(
            [
                search_event("t", phase="inquiry"),
                search_event("t", hits=[("kn-piman-fd-version-diff", [DOC_S2])], query_hash="qh-2"),
                outcome_event("t", grounded=[label(DOC_S1)]),
            ]
        )
        signals = traces.compute_signals(bundle)
        unread = next(s for s in signals if s["code"] == "STAGE3_REFERENCE_WITHOUT_BODY")
        self.assertIn(DOC_S1, unread["detail"])

    def test_full_body_read_counts_as_delivered(self) -> None:
        bundle = self.bundle(
            [
                search_event("t", hits=[]),
                knowledge_event("t", "kn-piman-s1-syndromes", docs=[DOC_S1]),
                outcome_event("t"),
            ]
        )
        self.assertNotIn("STAGE3_REFERENCE_WITHOUT_BODY", codes(bundle))
        self.assertIn("EMPTY_RESULT", codes(bundle))

    def test_citation_signals(self) -> None:
        bundle = self.bundle([search_event("t"), outcome_event("t", grounded=[], dropped=["伪造出处（2099）"])])
        self.assertEqual(codes(bundle), {"CITATION_DROPPED", "NO_GROUNDED_REFERENCE"})

    def test_real_dropped_citations_are_described_without_text(self) -> None:
        dropped = [{"chars": 58, "doc_ids": [DOC_S1], "unknown_doc_id_count": 1}, {"chars": 9, "doc_ids": [], "unknown_doc_id_count": 0, "text": "合成引用"}]
        bundle = self.bundle([search_event("t"), outcome_event("t", dropped=dropped)])
        detail = next(s["detail"] for s in traces.compute_signals(bundle) if s["code"] == "CITATION_DROPPED")
        self.assertEqual(detail, f"未记录原文（58 字，提及 {DOC_S1}，另有 1 个未知文献编号）；合成引用")

    def test_filter_and_limit_signals_carry_knowledge_ids(self) -> None:
        bundle = self.bundle(
            [
                search_event(
                    "t",
                    phase="inquiry",
                    excluded=["kn-piman-fd-version-diff"],
                    candidates=[
                        {"knowledge_id": "kn-piman-s1-syndromes", "outcome": "hit", "rank": 1, "score": 9},
                        {"knowledge_id": "kn-piman-diff-pairs", "outcome": "cut_by_limit", "rank": 4, "score": 2},
                    ],
                )
            ]
        )
        details = {s["code"]: s["detail"] for s in traces.compute_signals(bundle)}
        self.assertEqual(details["FILTER_EXCLUDED"], "kn-piman-fd-version-diff")
        self.assertEqual(details["CUT_BY_LIMIT"], "kn-piman-diff-pairs")

    def test_repetition_signals_are_hints_not_verdicts(self) -> None:
        bundle = self.bundle(
            [
                search_event("t", phase="inquiry", query_hash="same"),
                search_event("t", phase="inquiry", query_hash="same"),
                search_event("t", phase="inquiry", query_hash="other"),
                search_event("t", phase="inquiry", query_hash="third"),
            ]
        )
        found = codes(bundle)
        self.assertTrue({"REPEATED_QUERY", "REPEATED_HITS", "MANY_CALLS"} <= found)
        for signal in traces.compute_signals(bundle):
            self.assertIn(signal["layer"], {"retrieval", "evidence_delivery", "citation", "knowledge_base"})


class EvidenceRestoreTests(QualityTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.bundle = traces.group_bundles(
            [
                search_event("t", hits=[("kn-piman-s1-syndromes", [DOC_S1])]),
                knowledge_event("t", "kn-piman-diff-pairs"),
                knowledge_event("t", "kn-piman-fd-version-diff", content_sha256=sha("kn-piman-fd-version-diff", "old")),
                knowledge_event("t", "kn-piman-retired"),
                knowledge_event("t", "kn-unknown", found=False),
            ]
        )[0]

    def test_restoration_against_current_catalog(self) -> None:
        current = {
            "kn-piman-s1-syndromes": sha("kn-piman-s1-syndromes", "v2"),
            "kn-piman-diff-pairs": sha("kn-piman-diff-pairs"),
            "kn-piman-fd-version-diff": sha("kn-piman-fd-version-diff"),
        }
        items = {(e["knowledge_id"], e["kind"]): e for e in traces.evidence_items(self.bundle, current)}
        self.assertEqual(len(items), 4, "not-found reads are not evidence")
        excerpt = items[("kn-piman-s1-syndromes", "excerpt")]
        self.assertEqual((excerpt["restore"], excerpt["current"]), ("exact", "changed"))
        same = items[("kn-piman-diff-pairs", "full_body")]
        self.assertEqual((same["restore"], same["current"]), ("matched_current", "same"))
        edited = items[("kn-piman-fd-version-diff", "full_body")]
        self.assertEqual((edited["restore"], edited["current"]), ("unrecoverable", "changed"))
        retired = items[("kn-piman-retired", "full_body")]
        self.assertEqual((retired["restore"], retired["current"]), ("unrecoverable", "missing"))

        changed = next(s for s in traces.compute_signals(self.bundle, current) if s["code"] == "KNOWLEDGE_CHANGED")
        self.assertEqual(changed["detail"], "kn-piman-fd-version-diff、kn-piman-retired、kn-piman-s1-syndromes")

    def test_without_current_catalog_restoration_is_unknown(self) -> None:
        items = traces.evidence_items(self.bundle, None)
        self.assertEqual({e["current"] for e in items}, {"unknown"})
        self.assertEqual({e["restore"] for e in items if e["kind"] == "full_body"}, {"unknown"})
        self.assertNotIn("KNOWLEDGE_CHANGED", codes(self.bundle, None))
