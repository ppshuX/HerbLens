"""Local-only internal endpoints letting the Quality workbench call the real retrieval service.

Every route answers 404 unless DEBUG is on, HERBLENS_QUALITY_API_TOKEN is set, the caller is on
loopback, and the request carries the matching X-HerbLens-Quality-Token header. Search goes through
the same KnowledgeRetrievalService the Agent tools use with the same parameters as
search_shared_knowledge (query, topics, limit), is not recorded as a runtime trace, and only entries
eligible for formal retrieval are exposed. No response includes original-document local text.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import subprocess
import time
from pathlib import Path
from typing import Any

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from django.views.decorators.csrf import csrf_exempt

from agent_runtime.conversation_service import resolve_active_retrieval_service
from agent_runtime.knowledge_retrieval.backends.mvp_keyword import (
    ELIGIBLE_INDEX_STATUSES,
    ELIGIBLE_REVIEW_STATUSES,
)
from agent_runtime.retrieval_trace import data_class, fingerprint, trace_enabled
from agent_runtime.tools.knowledge_tools import _format_source_label
from knowledge.models import KnowledgeEntry, Topic
from knowledge.services.curated import load_entry_markdown

API_SCHEMA = "herblens.quality-api.v1"
# Mirrors search_shared_knowledge: default 3 results, clamped to 1..5.
TOOL_DEFAULT_LIMIT = 3
TOOL_MAX_LIMIT = 5
MAX_QUERY_CHARS = 2000
_LOOPBACK_ADDRS = frozenset({"127.0.0.1", "::1"})
_SEARCH_FIELDS = frozenset({"query", "topics", "limit", "include_content"})

_RUNTIME_DIR = Path(__file__).resolve().parent
_RETRIEVAL_CODE_PATHS = (
    _RUNTIME_DIR / "knowledge_retrieval",
    _RUNTIME_DIR / "tools" / "knowledge_tools.py",
    _RUNTIME_DIR.parent / "knowledge" / "services" / "curated.py",
)


def _retrieval_code_fingerprint() -> str:
    digest = hashlib.sha256()
    files: list[Path] = []
    for path in _RETRIEVAL_CODE_PATHS:
        files.extend(sorted(path.rglob("*.py")) if path.is_dir() else [path])
    for file in files:
        digest.update(file.relative_to(_RUNTIME_DIR.parent).as_posix().encode("utf-8"))
        digest.update(file.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:16]


# Captured when the server process loads this module, to detect code edits without a restart.
_STARTUP_CODE_FINGERPRINT = _retrieval_code_fingerprint()


def _json(payload: dict[str, Any], status: int = 200) -> JsonResponse:
    return JsonResponse(payload, status=status, json_dumps_params={"ensure_ascii": False})


def _guard(request: HttpRequest) -> JsonResponse | None:
    token = str(getattr(settings, "QUALITY_API_TOKEN", "") or "")
    supplied = request.headers.get("X-HerbLens-Quality-Token", "")
    if (
        not settings.DEBUG
        or not token
        or request.META.get("REMOTE_ADDR") not in _LOOPBACK_ADDRS
        or not hmac.compare_digest(supplied.encode("utf-8"), token.encode("utf-8"))
    ):
        return _json({"error": "not_found"}, status=404)
    return None


def _git_state() -> dict[str, Any]:
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=settings.REPO_ROOT, capture_output=True, text=True, timeout=5,
        )
        status = subprocess.run(
            ["git", "status", "--porcelain", "--", "backend", "knowledge", "skills"],
            cwd=settings.REPO_ROOT, capture_output=True, text=True, timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return {"commit": None, "product_dirty": None}
    return {
        "commit": commit.stdout.strip() or None,
        "product_dirty": bool(status.stdout.strip()) if status.returncode == 0 else None,
    }


def _source_payload(src: Any) -> dict[str, Any]:
    return {
        "doc_id": src.doc_id,
        "title": src.title,
        "edition_or_version": src.edition_or_version,
        "section": src.section,
        "page_range": src.page_range,
        "evidence_role": src.evidence_role,
        "label": _format_source_label(src.doc_id, src.title, src.edition_or_version, src.section, src.page_range),
    }


def quality_meta_view(request: HttpRequest) -> JsonResponse:
    """`GET /api/internal/quality/meta/` — versions, knowledge catalog and fingerprints."""
    denied = _guard(request)
    if denied is not None:
        return denied
    if request.method != "GET":
        return _json({"error": "GET required"}, status=405)

    entries: list[dict[str, Any]] = []
    knowledge_digest = hashlib.sha256()
    for entry in KnowledgeEntry.objects.prefetch_related("topics", "source_links__document").order_by("entry_id"):
        topics = sorted(t.slug for t in entry.topics.all())
        links = sorted((l.document.doc_id, l.section, l.page_range) for l in entry.source_links.all())
        eligible = entry.review_status in ELIGIBLE_REVIEW_STATUSES and entry.index_status in ELIGIBLE_INDEX_STATUSES
        try:
            md_doc = load_entry_markdown(entry)
            body_sha: str | None = fingerprint(md_doc.body)
            db_hash_stale: bool | None = md_doc.sha256 != entry.content_sha256
        except FileNotFoundError:
            body_sha, db_hash_stale = None, None
        entries.append(
            {
                "knowledge_id": entry.entry_id,
                "title": entry.title,
                "summary": entry.summary,
                "entry_type": entry.entry_type,
                "topics": topics,
                "version": entry.version,
                "review_status": entry.review_status,
                "index_status": entry.index_status,
                "eligible": eligible,
                "content_sha256": body_sha,
                "file_missing": body_sha is None,
                "db_hash_stale": db_hash_stale,
                "source_doc_ids": [link[0] for link in links],
            }
        )
        if eligible:
            row = [entry.entry_id, entry.version, entry.review_status, entry.index_status, body_sha, topics, links]
            knowledge_digest.update(json.dumps(row, ensure_ascii=False).encode("utf-8"))

    current_code = _retrieval_code_fingerprint()
    return _json(
        {
            "schema": API_SCHEMA,
            "backend": resolve_active_retrieval_service().backend_name,
            "embedding_model": None,
            "index": "none: curated Markdown read at query time, gated by review/index status",
            "retrieval_defaults": {"tool_limit_default": TOOL_DEFAULT_LIMIT, "tool_limit_max": TOOL_MAX_LIMIT},
            "code": {
                "git": _git_state(),
                "retrieval_fingerprint_startup": _STARTUP_CODE_FINGERPRINT,
                "retrieval_fingerprint_current": current_code,
                "server_matches_disk": current_code == _STARTUP_CODE_FINGERPRINT,
            },
            "knowledge": {
                "fingerprint": knowledge_digest.hexdigest()[:16],
                "eligible_count": sum(1 for e in entries if e["eligible"]),
                "entries": entries,
            },
            "topics": [
                {"slug": t.slug, "name": t.name, "aliases": list(t.aliases or [])}
                for t in Topic.objects.order_by("slug")
            ],
            "trace": {"enabled": trace_enabled(), "data_class": data_class()},
        }
    )


@csrf_exempt
def quality_search_view(request: HttpRequest) -> JsonResponse:
    """`POST /api/internal/quality/retrieval/search/` — run the real search, untraced."""
    denied = _guard(request)
    if denied is not None:
        return denied
    if request.method != "POST":
        return _json({"error": "POST required"}, status=405)
    try:
        body = json.loads(request.body.decode("utf-8") or "{}")
    except (UnicodeDecodeError, json.JSONDecodeError):
        return _json({"error": "invalid JSON body"}, status=400)
    if not isinstance(body, dict):
        return _json({"error": "JSON object required"}, status=400)
    unknown = sorted(set(body) - _SEARCH_FIELDS)
    if unknown:
        return _json({"error": f"unsupported fields {unknown}; allowed: {sorted(_SEARCH_FIELDS)}"}, status=400)

    query = body.get("query")
    if not isinstance(query, str) or not query.strip() or len(query) > MAX_QUERY_CHARS:
        return _json({"error": f"query must be a non-empty string of at most {MAX_QUERY_CHARS} characters"}, status=400)
    topics = body.get("topics")
    if topics is not None and (not isinstance(topics, list) or not all(isinstance(t, str) for t in topics)):
        return _json({"error": "topics must be a list of strings"}, status=400)
    raw_limit = body.get("limit", TOOL_DEFAULT_LIMIT)
    if not isinstance(raw_limit, int) or isinstance(raw_limit, bool):
        return _json({"error": "limit must be an integer"}, status=400)
    limit = max(1, min(raw_limit, TOOL_MAX_LIMIT))
    include_content = body.get("include_content", False) is True

    service = resolve_active_retrieval_service()
    started = time.perf_counter()
    # Same call as search_shared_knowledge, so evaluation measures exactly what the model gets.
    result = service.search_knowledge(query=query, topics=topics, limit=limit)
    latency_ms = round((time.perf_counter() - started) * 1000, 2)

    hits = []
    for rank, hit in enumerate(result.hits, start=1):
        item = {
            "rank": rank,
            "knowledge_id": hit.knowledge_id,
            "title": hit.title,
            "entry_type": hit.entry_type,
            "topics": list(hit.topics),
            "version": hit.version,
            "review_status": hit.review_status,
            "index_status": hit.index_status,
            "score": hit.internal_score,
            "excerpt": hit.excerpt,
            "content_sha256": fingerprint(hit.content),
            "sources": [_source_payload(src) for src in hit.sources],
        }
        if include_content:
            item["content"] = hit.content
        hits.append(item)

    return _json(
        {
            "schema": API_SCHEMA,
            "backend": result.backend_name,
            "latency_ms": latency_ms,
            "request": {"query": query, "topics": topics, "limit": limit},
            "result": {
                "hits": hits,
                "sufficient_local_hits": result.sufficient_local_hits,
                "empty_reason": result.empty_reason,
                "total_candidates_checked": result.total_candidates_checked,
                "filtered_topics": list(result.filtered_topics),
            },
            "diagnostics": result.diagnostics,
        }
    )


def quality_knowledge_view(request: HttpRequest, knowledge_id: str) -> JsonResponse:
    """`GET /api/internal/quality/knowledge/<id>/` — current curated entry body and provenance."""
    denied = _guard(request)
    if denied is not None:
        return denied
    if request.method != "GET":
        return _json({"error": "GET required"}, status=405)
    # Same gate as get_knowledge: draft or unverified entries are never exposed.
    detail = resolve_active_retrieval_service().get_knowledge(knowledge_id, include_unverified=False)
    if detail is None:
        return _json({"error": "knowledge_not_found", "knowledge_id": knowledge_id}, status=404)
    return _json(
        {
            "schema": API_SCHEMA,
            "knowledge_id": detail.knowledge_id,
            "title": detail.title,
            "entry_type": detail.entry_type,
            "summary": detail.summary,
            "topics": list(detail.topics),
            "version": detail.version,
            "review_status": detail.review_status,
            "index_status": detail.index_status,
            "eligible": detail.review_status in ELIGIBLE_REVIEW_STATUSES
            and detail.index_status in ELIGIBLE_INDEX_STATUSES,
            "content": detail.content,
            "content_sha256": fingerprint(detail.content),
            "sources": [_source_payload(src) for src in detail.sources],
        }
    )
