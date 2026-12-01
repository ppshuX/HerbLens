"""Local JSONL retrieval traces read offline by the Quality workbench.

Only formal-mode turns receive a trace_id, so temporary chats never reach this module. Recording
follows DEBUG (HERBLENS_RETRIEVAL_TRACE=0 turns it off), never raises into the conversation, and
keeps data minimal:
- query text, extracted terms, syndrome directions and the model's raw citation text are written
  only when the environment declares synthetic data (HERBLENS_TRACE_DATA_CLASS=synthetic);
- full knowledge bodies are kept as fingerprints, while excerpts actually shown to the model are
  stored verbatim so historical evidence stays distinguishable from later knowledge edits;
- user messages, dialogue and original-document local text are never written.
Files are named by local date and pruned after RETRIEVAL_TRACE_RETENTION_DAYS.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import secrets
import threading
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, Sequence

from django.conf import settings
from django.utils import timezone

if TYPE_CHECKING:
    from agent_runtime.dependencies import HerbLensDeps
    from agent_runtime.knowledge_retrieval.types import DocumentDetail, KnowledgeDetail, RetrievalResult
    from agent_runtime.schemas import ConvergenceAssessment

SCHEMA = "herblens.retrieval.v1"
_TRACE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl$")
_DOC_ID_RE = re.compile(r"doc-[a-z0-9][a-z0-9-]*")
_write_lock = threading.Lock()
_pruned: set[str] = set()
logger = logging.getLogger(__name__)


def trace_enabled() -> bool:
    return bool(settings.DEBUG) and str(getattr(settings, "RETRIEVAL_TRACE", "")).strip() != "0"


def data_class() -> str:
    return "synthetic" if getattr(settings, "RETRIEVAL_TRACE_DATA_CLASS", "real") == "synthetic" else "real"


def new_trace_id() -> str:
    return f"tr-{secrets.token_urlsafe(12)}"


def fingerprint(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _keyed_digest(value: str) -> str:
    key = str(settings.SECRET_KEY).encode("utf-8")
    return hmac.new(key, value.encode("utf-8"), hashlib.sha256).hexdigest()[:16]


def _query_hash(query: str, topics: Sequence[str] | None) -> str:
    normalized = " ".join((query or "").lower().split())
    return _keyed_digest(f"query:{normalized}|{','.join(sorted(topics or []))}")


def _delivered(tool_return: str) -> dict[str, Any]:
    return {"chars": len(tool_return or ""), "sha256": fingerprint(tool_return)}


def _search_payload(
    *,
    query: str,
    topics: Sequence[str] | None,
    limit: int,
    result: RetrievalResult,
    latency_ms: float,
    tool_return: str,
    hit_labels: list[list[str]],
    citations_added: list[str],
    synthetic: bool,
) -> dict[str, Any]:
    diag = result.diagnostics or {}
    request: dict[str, Any] = {
        "query_chars": len(query or ""),
        "query_hash": _query_hash(query, topics),
        "topics": list(topics or []),
        "limit": limit,
    }
    processing: dict[str, Any] = {
        "backend": result.backend_name,
        "filtered_topics": list(result.filtered_topics),
        "excluded_by_filters": list(diag.get("excluded_by_filters", [])),
        "candidates_checked": result.total_candidates_checked,
    }
    if synthetic:
        request["query"] = query
        processing["domain_terms"] = list(diag.get("domain_terms", []))
        processing["generic_terms"] = list(diag.get("generic_terms", []))

    candidates = []
    for cand in diag.get("candidates", []):
        item = {key: cand.get(key) for key in ("knowledge_id", "score", "outcome", "rank")}
        if synthetic:
            item["matched_terms"] = list(cand.get("matched_terms", []))
        candidates.append(item)

    hits = []
    for idx, hit in enumerate(result.hits):
        hits.append(
            {
                "rank": idx + 1,
                "knowledge_id": hit.knowledge_id,
                "title": hit.title,
                "entry_type": hit.entry_type,
                "version": hit.version,
                "review_status": hit.review_status,
                "index_status": hit.index_status,
                "score": hit.internal_score,
                "content_sha256": fingerprint(hit.content),
                "content_chars": len(hit.content),
                "source_doc_ids": [src.doc_id for src in hit.sources],
                "source_labels": hit_labels[idx] if idx < len(hit_labels) else [],
                "excerpt": hit.excerpt,
                "excerpt_sha256": fingerprint(hit.excerpt),
            }
        )

    return {
        "event": "retrieval.call",
        "tool": "search_shared_knowledge",
        "request": request,
        "processing": processing,
        "candidates": candidates,
        "hits": hits,
        "sufficient_local_hits": result.sufficient_local_hits,
        "empty_reason": result.empty_reason,
        "delivered": _delivered(tool_return),
        "citations_added": list(citations_added),
        "latency_ms": round(latency_ms, 2),
    }


def _knowledge_payload(
    *,
    knowledge_id: str,
    detail: KnowledgeDetail | None,
    labels: list[str],
    latency_ms: float,
    tool_return: str,
    citations_added: list[str],
    synthetic: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {"found": detail is not None}
    if detail is not None:
        result.update(
            {
                "title": detail.title,
                "version": detail.version,
                "review_status": detail.review_status,
                "index_status": detail.index_status,
                "content_sha256": fingerprint(detail.content),
                "content_chars": len(detail.content),
                "source_doc_ids": [src.doc_id for src in detail.sources],
                "source_labels": list(labels),
            }
        )
    return {
        "event": "retrieval.call",
        "tool": "get_knowledge",
        "request": {"knowledge_id": knowledge_id},
        "result": result,
        "delivered": _delivered(tool_return),
        "citations_added": list(citations_added),
        "latency_ms": round(latency_ms, 2),
    }


def _document_payload(
    *,
    document_id: str,
    doc: DocumentDetail | None,
    load_local_text: bool,
    local_text_returned: bool,
    blocked_for_remote: bool,
    label: str,
    latency_ms: float,
    tool_return: str,
    citations_added: list[str],
    synthetic: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {"found": doc is not None}
    if doc is not None:
        result.update(
            {
                "verification_status": doc.verification_status,
                "license_status": doc.license_status,
                "fulltext_status": doc.fulltext_status,
                "local_text_returned": local_text_returned,
                "blocked_for_remote": blocked_for_remote,
                "label": label,
            }
        )
    return {
        "event": "retrieval.call",
        "tool": "get_source_document",
        "request": {"document_id": document_id, "load_local_text": load_local_text},
        "result": result,
        "delivered": _delivered(tool_return),
        "citations_added": list(citations_added),
        "latency_ms": round(latency_ms, 2),
    }


def _dropped_reference(ref: str, known_doc_ids: set[str], synthetic: bool) -> dict[str, Any]:
    """A model citation that failed validation.

    It is model free text and may restate syndrome names or patient facts, so real records keep
    only its length and which known document ids it mentions; the text itself is synthetic-only.
    """
    mentioned = list(dict.fromkeys(_DOC_ID_RE.findall(ref)))
    item: dict[str, Any] = {
        "chars": len(ref),
        "doc_ids": [doc_id for doc_id in mentioned if doc_id in known_doc_ids],
        "unknown_doc_id_count": sum(1 for doc_id in mentioned if doc_id not in known_doc_ids),
    }
    if synthetic:
        item["text"] = ref
    return item


def _convergence_payload(
    *,
    raw: ConvergenceAssessment,
    grounded: ConvergenceAssessment,
    citations_before: list[str],
    citations_after: list[str],
    latency_ms: float,
    synthetic: bool,
) -> dict[str, Any]:
    model_refs = [ref.strip() for ref in raw.professional_references if ref.strip()]
    # Grounded references are verbatim system source labels, so they are safe to keep.
    grounded_refs = list(grounded.professional_references)
    known_doc_ids = set(_DOC_ID_RE.findall(" ".join(citations_after)))
    if synthetic:
        directions = [cand.model_dump() for cand in grounded.candidate_directions]
    else:
        directions = [{"tendency_level": cand.tendency_level} for cand in grounded.candidate_directions]
    payload: dict[str, Any] = {
        "event": "convergence.outcome",
        "citations_before": list(citations_before),
        "citations_after": list(citations_after),
        "model_reference_count": len(model_refs),
        "grounded_references": grounded_refs,
        "dropped_references": [
            _dropped_reference(ref, known_doc_ids, synthetic) for ref in model_refs if ref not in grounded_refs
        ],
        "model_decision": raw.decision,
        "decision": grounded.decision,
        "convergence_mode": grounded.convergence_mode,
        "no_grounded_reference": not grounded_refs,
        "candidate_directions": directions,
        "limitations_count": len(grounded.limitations),
        "latency_ms": round(latency_ms, 2),
    }
    if synthetic:
        payload["model_references"] = model_refs
    return payload


def _prune_old_files(directory: Path, today: date) -> None:
    key = f"{directory}|{today.isoformat()}"
    if key in _pruned:
        return
    retention = int(getattr(settings, "RETRIEVAL_TRACE_RETENTION_DAYS", 30))
    cutoff = today - timedelta(days=retention)
    for path in directory.glob("*.jsonl"):
        match = _TRACE_FILE_RE.match(path.name)
        if match and date.fromisoformat(match.group(1)) < cutoff:
            path.unlink(missing_ok=True)
    _pruned.add(key)


def _write(deps: HerbLensDeps, payload: dict[str, Any]) -> None:
    now = timezone.localtime()
    event = {
        "schema": SCHEMA,
        "event_id": f"ev-{secrets.token_urlsafe(9)}",
        "ts": now.isoformat(timespec="milliseconds"),
        "trace_id": deps.trace_id,
        "session_ref": _keyed_digest(f"session:{deps.session_id}"),
        "consultation_seq": deps.consultation_seq,
        "phase": deps.trace_phase or "unknown",
        "data_class": data_class(),
        **payload,
    }
    line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
    directory = Path(settings.RETRIEVAL_TRACE_DIR)
    with _write_lock:
        directory.mkdir(parents=True, exist_ok=True)
        _prune_old_files(directory, now.date())
        with (directory / f"{now.date().isoformat()}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")


def _record(deps: HerbLensDeps, build: Callable[..., dict[str, Any]], **kwargs: Any) -> None:
    if not deps.trace_id or not trace_enabled():
        return
    try:
        _write(deps, build(synthetic=data_class() == "synthetic", **kwargs))
    except Exception as exc:  # Recording must never break the conversation.
        logger.warning("Retrieval trace skipped: %s", type(exc).__name__)


def record_search(deps: HerbLensDeps, **kwargs: Any) -> None:
    _record(deps, _search_payload, **kwargs)


def record_knowledge(deps: HerbLensDeps, **kwargs: Any) -> None:
    _record(deps, _knowledge_payload, **kwargs)


def record_document(deps: HerbLensDeps, **kwargs: Any) -> None:
    _record(deps, _document_payload, **kwargs)


def record_convergence(deps: HerbLensDeps, **kwargs: Any) -> None:
    _record(deps, _convergence_payload, **kwargs)
