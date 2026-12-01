"""Read HerbLens JSONL retrieval traces, group them per turn, and derive suspicious signals.

Signals are rule-based hints for a human to look at; none of them is treated as a Badcase.
Evidence restoration compares recorded fingerprints with the current knowledge catalog so that
historical evidence is never confused with edited knowledge.
"""

from __future__ import annotations

import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from django.conf import settings

# Thresholds for suspicious retrieval patterns (hints only).
MANY_CALLS_PER_PHASE = 4

SIGNAL_DEFINITIONS: dict[str, tuple[str, str]] = {
    "STAGE3_NO_RETRIEVAL": ("retrieval", "阶段 3 未调用知识检索，只能看到之前留下的出处标签"),
    "STAGE3_REFERENCE_WITHOUT_BODY": ("evidence_delivery", "采信的出处在阶段 3 没有对应摘录或正文交给模型"),
    "CITATION_DROPPED": ("citation", "模型引用未通过出处校验，已被剔除"),
    "NO_GROUNDED_REFERENCE": ("citation", "收束结果没有通过校验的专业出处"),
    "EMPTY_RESULT": ("retrieval", "检索结果为空"),
    "FILTER_EXCLUDED": ("retrieval", "部分合格条目被主题或过滤条件排除"),
    "CUT_BY_LIMIT": ("retrieval", "部分候选因数量上限被截断"),
    "REPEATED_QUERY": ("retrieval", "同一查询在同一轮中重复检索"),
    "REPEATED_HITS": ("retrieval", "多次检索返回完全相同的命中集合"),
    "MANY_CALLS": ("retrieval", f"同一阶段检索调用不少于 {MANY_CALLS_PER_PHASE} 次"),
    "KNOWLEDGE_CHANGED": ("knowledge_base", "当时的证据与当前知识库内容不一致"),
}


def label_doc_id(label: str) -> str:
    """Source labels end with the document id, e.g. '标题 · 版本 · 定位 · doc-xxx'."""
    tail = (label or "").rsplit(" · ", 1)[-1].strip()
    return tail if tail.startswith("doc-") else ""


def describe_dropped(ref: str | dict[str, Any]) -> str:
    """Dropped citations are model free text; real records only keep their length and known doc ids."""
    if isinstance(ref, str):
        return ref
    if ref.get("text"):
        return ref["text"]
    docs = "、".join(ref.get("doc_ids") or []) or "无已知文献"
    unknown = f"，另有 {ref['unknown_doc_id_count']} 个未知文献编号" if ref.get("unknown_doc_id_count") else ""
    return f"未记录原文（{ref.get('chars', 0)} 字，提及 {docs}{unknown}）"


def read_events(trace_dir: Path | None = None) -> tuple[list[dict[str, Any]], int]:
    directory = Path(trace_dir or settings.QUALITY_TRACE_DIR)
    events: list[dict[str, Any]] = []
    malformed = 0
    if not directory.is_dir():
        return events, malformed
    for path in sorted(directory.glob("*.jsonl")):
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                malformed += 1
                continue
            if isinstance(event, dict) and event.get("trace_id"):
                events.append(event)
            else:
                malformed += 1
    return events, malformed


def group_bundles(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in events:
        grouped[event["trace_id"]].append(event)
    bundles = []
    for trace_id, items in grouped.items():
        items.sort(key=lambda e: e.get("ts", ""))
        calls = [e for e in items if e.get("event") == "retrieval.call"]
        outcome = next((e for e in items if e.get("event") == "convergence.outcome"), None)
        first = items[0]
        bundles.append(
            {
                "trace_id": trace_id,
                "started_at": first.get("ts", ""),
                "session_ref": first.get("session_ref", ""),
                "consultation_seq": max(e.get("consultation_seq", 0) for e in items),
                "data_class": "synthetic" if all(e.get("data_class") == "synthetic" for e in items) else "real",
                "phases": sorted({e.get("phase", "unknown") for e in items}),
                "calls": calls,
                "outcome": outcome,
            }
        )
    bundles.sort(key=lambda b: b["started_at"], reverse=True)
    return bundles


def _signal(code: str, detail: str = "") -> dict[str, str]:
    layer, label = SIGNAL_DEFINITIONS[code]
    return {"code": code, "layer": layer, "label": label, "detail": detail}


def delivered_doc_ids(calls: list[dict[str, Any]], phase: str) -> set[str]:
    """Documents whose excerpt or body was actually handed to the model in the given phase."""
    doc_ids: set[str] = set()
    for call in calls:
        if call.get("phase") != phase:
            continue
        if call.get("tool") == "search_shared_knowledge":
            for hit in call.get("hits", []):
                doc_ids.update(hit.get("source_doc_ids", []))
        elif call.get("tool") == "get_knowledge" and call.get("result", {}).get("found"):
            doc_ids.update(call["result"].get("source_doc_ids", []))
    return doc_ids


def compute_signals(bundle: dict[str, Any], current: dict[str, str | None] | None = None) -> list[dict[str, str]]:
    signals: list[dict[str, str]] = []
    calls = bundle["calls"]
    outcome = bundle.get("outcome")
    searches = [c for c in calls if c.get("tool") == "search_shared_knowledge"]

    if outcome is not None:
        stage3_calls = [c for c in calls if c.get("phase") == "convergence"]
        if not stage3_calls:
            signals.append(_signal("STAGE3_NO_RETRIEVAL"))
        delivered = delivered_doc_ids(calls, "convergence")
        unread = [ref for ref in outcome.get("grounded_references", []) if label_doc_id(ref) not in delivered]
        if unread:
            signals.append(_signal("STAGE3_REFERENCE_WITHOUT_BODY", "；".join(unread)))
        if outcome.get("dropped_references"):
            detail = "；".join(describe_dropped(ref) for ref in outcome["dropped_references"])
            signals.append(_signal("CITATION_DROPPED", detail))
        if outcome.get("no_grounded_reference"):
            signals.append(_signal("NO_GROUNDED_REFERENCE"))

    if any(not s.get("hits") for s in searches):
        signals.append(_signal("EMPTY_RESULT"))
    excluded = sorted({k for s in searches for k in s.get("processing", {}).get("excluded_by_filters", [])})
    if excluded:
        signals.append(_signal("FILTER_EXCLUDED", "、".join(excluded)))
    cut = sorted({c["knowledge_id"] for s in searches for c in s.get("candidates", []) if c.get("outcome") == "cut_by_limit"})
    if cut:
        signals.append(_signal("CUT_BY_LIMIT", "、".join(cut)))

    query_counts = Counter(s.get("request", {}).get("query_hash") for s in searches)
    if any(count >= 2 for key, count in query_counts.items() if key):
        signals.append(_signal("REPEATED_QUERY"))
    hit_sets = Counter(tuple(h["knowledge_id"] for h in s.get("hits", [])) for s in searches if s.get("hits"))
    if any(count >= 2 for count in hit_sets.values()):
        signals.append(_signal("REPEATED_HITS"))
    phase_counts = Counter(c.get("phase") for c in calls)
    busy = [phase for phase, count in phase_counts.items() if count >= MANY_CALLS_PER_PHASE]
    if busy:
        signals.append(_signal("MANY_CALLS", "、".join(busy)))

    if current is not None:
        changed = sorted(
            {
                e["knowledge_id"]
                for e in evidence_items(bundle, current)
                if e["current"] in {"changed", "missing"}
            }
        )
        if changed:
            signals.append(_signal("KNOWLEDGE_CHANGED", "、".join(changed)))
    return signals


def evidence_items(bundle: dict[str, Any], current: dict[str, str | None] | None) -> list[dict[str, Any]]:
    """List evidence handed to the model with its restoration status.

    restore: exact (excerpt stored verbatim), matched_current (only a fingerprint was stored and it
    equals the current body), unrecoverable (fingerprint differs or entry missing), unknown
    (current knowledge unavailable). current: same / changed / missing / unknown.
    """
    items = []
    for call in bundle["calls"]:
        if call.get("tool") == "search_shared_knowledge":
            for hit in call.get("hits", []):
                state = _compare(hit.get("content_sha256"), hit["knowledge_id"], current)
                items.append(
                    {
                        "event_id": call.get("event_id"),
                        "phase": call.get("phase"),
                        "knowledge_id": hit["knowledge_id"],
                        "kind": "excerpt",
                        "restore": "exact",
                        "current": state,
                    }
                )
        elif call.get("tool") == "get_knowledge" and call.get("result", {}).get("found"):
            kid = call["request"]["knowledge_id"]
            state = _compare(call["result"].get("content_sha256"), kid, current)
            restore = {"same": "matched_current", "unknown": "unknown"}.get(state, "unrecoverable")
            items.append(
                {
                    "event_id": call.get("event_id"),
                    "phase": call.get("phase"),
                    "knowledge_id": kid,
                    "kind": "full_body",
                    "restore": restore,
                    "current": state,
                }
            )
    return items


def _compare(recorded: str | None, knowledge_id: str, current: dict[str, str | None] | None) -> str:
    if current is None:
        return "unknown"
    if knowledge_id not in current or current[knowledge_id] is None:
        return "missing"
    return "same" if current[knowledge_id] == recorded else "changed"


def current_fingerprints(meta: dict[str, Any] | None) -> dict[str, str | None] | None:
    if not meta:
        return None
    return {e["knowledge_id"]: e.get("content_sha256") for e in meta.get("knowledge", {}).get("entries", [])}


def summarize(bundle: dict[str, Any], current: dict[str, str | None] | None = None) -> dict[str, Any]:
    outcome = bundle.get("outcome") or {}
    tools = Counter(c.get("tool") for c in bundle["calls"])
    return {
        "trace_id": bundle["trace_id"],
        "started_at": bundle["started_at"],
        "session_ref": bundle["session_ref"],
        "consultation_seq": bundle["consultation_seq"],
        "data_class": bundle["data_class"],
        "phases": bundle["phases"],
        "call_count": len(bundle["calls"]),
        "tool_counts": dict(tools),
        "hit_count": sum(len(c.get("hits", [])) for c in bundle["calls"]),
        "has_outcome": bool(bundle.get("outcome")),
        "decision": outcome.get("decision"),
        "convergence_mode": outcome.get("convergence_mode"),
        "signals": [s["code"] for s in compute_signals(bundle, current)],
    }


def load_bundles(trace_dir: Path | None = None) -> tuple[list[dict[str, Any]], int]:
    events, malformed = read_events(trace_dir)
    return group_bundles(events), malformed


def find_bundle(trace_id: str, trace_dir: Path | None = None) -> dict[str, Any] | None:
    bundles, _ = load_bundles(trace_dir)
    bundle = next((b for b in bundles if b["trace_id"] == trace_id), None)
    if bundle is None:
        return None
    # Earlier turns of the same consultation help explain what stage 3 had seen.
    if bundle["consultation_seq"]:
        bundle["related_traces"] = [
            summarize(b)
            for b in bundles
            if b["trace_id"] != trace_id
            and b["session_ref"] == bundle["session_ref"]
            and b["consultation_seq"] == bundle["consultation_seq"]
        ]
    else:
        bundle["related_traces"] = []
    return bundle
