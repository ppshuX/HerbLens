"""Shared fixtures: temporary storage, a fake HerbLens client, and trace event builders.

Event builders mirror the HerbLens `herblens.retrieval.v1` JSONL schema so the reader is tested
against the same shape HerbLens writes, without importing any HerbLens code.
"""

from __future__ import annotations

import itertools
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any
from unittest import mock

from django.test import SimpleTestCase, override_settings

from qe.herblens import HerbLensUnavailable

KNOWLEDGE_IDS = (
    "kn-piman-overview-safety",
    "kn-piman-s1-syndromes",
    "kn-piman-diff-pairs",
    "kn-piman-fd-version-diff",
)
DOC_S1 = "doc-piman-consensus-2023"
DOC_S2 = "doc-fd-caim-2025"
_seq = itertools.count(1)

# Tests never reach a real model, whatever quality/.env contains.
UNCONFIGURED_LLM = {
    "provider": "openai_compatible",
    "base_url": "",
    "api_key": "",
    "model": "",
    "max_tokens": 512,
    "timeout_seconds": 5,
    "daily_calls": 3,
}
REMOTE_LLM = {**UNCONFIGURED_LLM, "base_url": "https://llm.example.invalid/v1", "api_key": "k", "model": "judge-model"}


def sha(knowledge_id: str, version: str = "v1") -> str:
    return f"sha-{knowledge_id}-{version}"


def label(doc_id: str, title: str = "痞满中医诊疗专家共识") -> str:
    return f"{title} · 2023 · §3.1 · pp.364–365 · {doc_id}"


def fake_meta(fingerprints: dict[str, str | None] | None = None, **overrides: Any) -> dict[str, Any]:
    fingerprints = fingerprints if fingerprints is not None else {k: sha(k) for k in KNOWLEDGE_IDS}
    entries = [
        {
            "knowledge_id": kid,
            "title": kid,
            "eligible": True,
            "content_sha256": value,
            "source_doc_ids": [DOC_S1],
        }
        for kid, value in fingerprints.items()
    ]
    meta = {
        "schema": "herblens.quality-api.v1",
        "backend": "mvp_keyword",
        "embedding_model": None,
        "retrieval_defaults": {"tool_limit_default": 3, "tool_limit_max": 5},
        "code": {
            "git": {"commit": "abc1234", "product_dirty": False},
            "retrieval_fingerprint_startup": "code-fp",
            "retrieval_fingerprint_current": "code-fp",
            "server_matches_disk": True,
        },
        "knowledge": {"fingerprint": "kn-fp", "eligible_count": len(entries), "entries": entries},
        "topics": [],
        "trace": {"enabled": True, "data_class": "synthetic"},
    }
    meta.update(overrides)
    return meta


class FakeHerbLens:
    """Stands in for HerbLensClient. `search_results` maps a query to a ranked list of hits."""

    def __init__(
        self,
        meta: dict[str, Any] | None = None,
        search_results: dict[str, list[dict[str, Any]]] | None = None,
        unavailable: bool = False,
        failing_queries: set[str] | None = None,
        bodies: dict[str, str] | None = None,
    ) -> None:
        self._meta = meta or fake_meta()
        self.search_results = search_results or {}
        self.unavailable = unavailable
        self.failing_queries = failing_queries or set()
        self.bodies = bodies or {}
        self.search_calls: list[dict[str, Any]] = []

    def meta(self) -> dict[str, Any]:
        if self.unavailable:
            raise HerbLensUnavailable("无法连接 HerbLens（测试）")
        return self._meta

    def search(self, query: str, *, topics=None, limit: int = 3, include_content: bool = False) -> dict[str, Any]:
        self.search_calls.append({"query": query, "topics": topics, "limit": limit, "include_content": include_content})
        if self.unavailable or query in self.failing_queries:
            raise HerbLensUnavailable("无法连接 HerbLens（测试）")
        hits = []
        for rank, hit in enumerate(self.search_results.get(query, [])[:limit], start=1):
            item = {
                "rank": rank,
                "knowledge_id": hit["knowledge_id"],
                "title": hit.get("title", hit["knowledge_id"]),
                "entry_type": "syndrome",
                "topics": ["piman"],
                "version": "1.0.0",
                "review_status": "source_verified",
                "index_status": "indexed",
                "score": hit.get("score", 10 - rank),
                "excerpt": hit.get("excerpt", ""),
                "content_sha256": sha(hit["knowledge_id"]),
                "sources": [],
            }
            if include_content:
                item["content"] = hit.get("content", hit.get("excerpt", ""))
            hits.append(item)
        return {
            "schema": "herblens.quality-api.v1",
            "backend": "mvp_keyword",
            "latency_ms": 1.5,
            "request": {"query": query, "topics": topics, "limit": limit},
            "result": {
                "hits": hits,
                "sufficient_local_hits": bool(hits),
                "empty_reason": None if hits else "no_match",
                "total_candidates_checked": 4,
                "filtered_topics": [],
            },
            "diagnostics": {"candidates": []},
        }

    def knowledge(self, knowledge_id: str, *, include_unverified: bool = False) -> dict[str, Any] | None:
        if self.unavailable:
            raise HerbLensUnavailable("无法连接 HerbLens（测试）")
        if knowledge_id not in self.bodies:
            return None
        return {"knowledge_id": knowledge_id, "content": self.bodies[knowledge_id], "content_sha256": sha(knowledge_id)}


def _base(trace_id: str, phase: str, **kw: Any) -> dict[str, Any]:
    n = next(_seq)
    return {
        "schema": "herblens.retrieval.v1",
        "event_id": f"ev-{n:05d}",
        "ts": kw.pop("ts", f"2026-11-30T10:{n // 60 % 60:02d}:{n % 60:02d}.000+08:00"),
        "trace_id": trace_id,
        "session_ref": kw.pop("session_ref", "sess-a"),
        "consultation_seq": kw.pop("consultation_seq", 1),
        "phase": phase,
        "data_class": kw.pop("data_class", "synthetic"),
    }


def search_event(
    trace_id: str,
    *,
    phase: str = "convergence",
    hits: list[tuple[str, list[str]]] | None = None,
    query_hash: str = "qh-1",
    candidates: list[dict[str, Any]] | None = None,
    excluded: list[str] | None = None,
    **kw: Any,
) -> dict[str, Any]:
    hits = [("kn-piman-s1-syndromes", [DOC_S1])] if hits is None else hits
    event = _base(trace_id, phase, **kw)
    event.update(
        {
            "event": "retrieval.call",
            "tool": "search_shared_knowledge",
            "request": {"query_chars": 8, "query_hash": query_hash, "topics": [], "limit": 3},
            "processing": {
                "backend": "mvp_keyword",
                "filtered_topics": [],
                "excluded_by_filters": list(excluded or []),
                "candidates_checked": 4,
            },
            "candidates": list(candidates or []),
            "hits": [
                {
                    "rank": rank,
                    "knowledge_id": kid,
                    "title": kid,
                    "content_sha256": sha(kid),
                    "source_doc_ids": docs,
                    "source_labels": [label(d) for d in docs],
                    "excerpt": f"{kid} 摘录",
                }
                for rank, (kid, docs) in enumerate(hits, start=1)
            ],
            "delivered": {"chars": 100, "sha256": "x"},
            "citations_added": [],
            "latency_ms": 3.2,
        }
    )
    return event


def knowledge_event(
    trace_id: str,
    knowledge_id: str,
    *,
    phase: str = "convergence",
    found: bool = True,
    content_sha256: str | None = None,
    docs: list[str] | None = None,
    **kw: Any,
) -> dict[str, Any]:
    event = _base(trace_id, phase, **kw)
    result: dict[str, Any] = {"found": found}
    if found:
        result.update(
            {
                "content_sha256": content_sha256 or sha(knowledge_id),
                "source_doc_ids": docs if docs is not None else [DOC_S1],
            }
        )
    event.update(
        {
            "event": "retrieval.call",
            "tool": "get_knowledge",
            "request": {"knowledge_id": knowledge_id},
            "result": result,
            "delivered": {"chars": 100, "sha256": "x"},
            "citations_added": [],
            "latency_ms": 1.1,
        }
    )
    return event


def outcome_event(
    trace_id: str,
    *,
    grounded: list[str] | None = None,
    dropped: list[str] | None = None,
    **kw: Any,
) -> dict[str, Any]:
    grounded = [label(DOC_S1)] if grounded is None else grounded
    event = _base(trace_id, "convergence", **kw)
    event.update(
        {
            "event": "convergence.outcome",
            "model_references": grounded + list(dropped or []),
            "grounded_references": grounded,
            "dropped_references": list(dropped or []),
            "decision": "converge",
            "convergence_mode": "tendency",
            "no_grounded_reference": not grounded,
            "candidate_directions": [],
            "limitations_count": 1,
            "latency_ms": 900.0,
        }
    )
    return event


def make_case(
    case_id: str,
    query: str,
    *,
    sources: list[str] | None = None,
    points: list[tuple[str, list[str], bool]] | None = None,
    expectation: str = "evidence",
    review: str = "approved",
) -> dict[str, Any]:
    """points: (point_id, phrases, required)."""
    if expectation == "empty":
        sources, points = [], []
    return {
        "case_id": case_id,
        "title": f"案例 {case_id}",
        "category": "knowledge_gap" if expectation == "empty" else "syndrome_criteria",
        "case_type": "knowledge_gap" if expectation == "empty" else "standard",
        "expectation": expectation,
        "request": {"query": query, "topics": ["piman"], "limit": 3},
        "acceptable_sources": sources if sources is not None else ["kn-piman-s1-syndromes"],
        "evidence_points": [
            {"point_id": pid, "description": f"证据点 {pid}", "phrases": phrases, "required": required}
            for pid, phrases, required in (points if points is not None else [("p1", ["主症必备"], True)])
        ],
        "review": {"status": review, "reviewed_at": None, "note": ""},
    }


class QualityTestCase(SimpleTestCase):
    """Runs every test against throwaway trace/local/dataset directories and a fake HerbLens."""

    def setUp(self) -> None:
        super().setUp()
        self.tmp = Path(tempfile.mkdtemp(prefix="qe-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.trace_dir = self.tmp / "traces"
        self.local_dir = self.tmp / "local"
        self.dataset_dir = self.tmp / "dataset"
        override = override_settings(
            QUALITY_TRACE_DIR=self.trace_dir,
            QUALITY_LOCAL_DIR=self.local_dir,
            QUALITY_DATASET_DIR=self.dataset_dir,
            QUALITY_RUN_SYNC=True,
            QUALITY_LLM=UNCONFIGURED_LLM,
        )
        override.enable()
        self.addCleanup(override.disable)
        self.herblens = FakeHerbLens()
        patcher = mock.patch("qe.herblens.get_client", side_effect=lambda: self.herblens)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_traces(self, events: list[dict[str, Any]], name: str = "2026-11-30.jsonl", extra: str = "") -> None:
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        lines = [json.dumps(e, ensure_ascii=False) for e in events]
        (self.trace_dir / name).write_text("\n".join(lines) + "\n" + extra, encoding="utf-8")

    def write_dataset(self, cases: list[dict[str, Any]], version: str = "0.1.0") -> None:
        (self.dataset_dir / "cases").mkdir(parents=True, exist_ok=True)
        meta = {"dataset_id": "test-set", "version": version, "title": "测试评测集"}
        (self.dataset_dir / "dataset.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
        for path in (self.dataset_dir / "cases").glob("*.json"):
            path.unlink()
        for case in cases:
            path = self.dataset_dir / "cases" / f"{case['case_id']}.json"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")

    def get_json(self, path: str) -> tuple[int, Any]:
        resp = self.client.get(path)
        return resp.status_code, resp.json()

    def post_json(self, path: str, body: dict[str, Any]) -> tuple[int, Any]:
        resp = self.client.post(path, data=json.dumps(body), content_type="application/json")
        return resp.status_code, resp.json()
