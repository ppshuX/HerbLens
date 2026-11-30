"""JSON API consumed by the Quality workbench frontend under /quality-api/."""

from __future__ import annotations

import json
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from pydantic import ValidationError

from qe import herblens, storage, traces
from qe.herblens import HerbLensError, HerbLensUnavailable


def _json(payload: Any, status: int = 200) -> JsonResponse:
    return JsonResponse(payload, status=status, safe=False, json_dumps_params={"ensure_ascii": False})


def _error(code: str, message: str, status: int) -> JsonResponse:
    return _json({"error": code, "message": message}, status=status)


def api(*methods: str) -> Callable:
    """Method check, JSON body parsing, and uniform error mapping.

    Write requests must be application/json, which also keeps plain cross-site form posts out.
    """

    def decorator(view: Callable) -> Callable:
        @wraps(view)
        def wrapper(request: HttpRequest, *args: Any, **kwargs: Any) -> JsonResponse:
            if request.method not in methods:
                return _error("method_not_allowed", f"仅支持 {', '.join(methods)}", 405)
            body: dict[str, Any] = {}
            if request.method != "GET":
                if request.content_type != "application/json":
                    return _error("json_required", "写请求需使用 application/json", 415)
                try:
                    body = json.loads(request.body.decode("utf-8") or "{}")
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return _error("invalid_json", "请求体不是合法 JSON", 400)
                if not isinstance(body, dict):
                    return _error("invalid_json", "请求体必须是 JSON 对象", 400)
            try:
                return _json(view(request, body, *args, **kwargs))
            except storage.NotFound as exc:
                return _error("not_found", f"未找到：{exc}", 404)
            except HerbLensUnavailable as exc:
                return _error("herblens_unavailable", str(exc), 503)
            except HerbLensError as exc:
                return _error("herblens_error", f"{exc}：{exc.payload}", 502)
            except (ValidationError, ValueError) as exc:
                return _error("invalid_request", str(exc), 400)

        return wrapper

    return decorator


def _try_meta() -> tuple[dict[str, Any] | None, str]:
    try:
        return herblens.get_client().meta(), ""
    except (HerbLensUnavailable, HerbLensError) as exc:
        return None, str(exc)


@api("GET")
def status_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    meta, meta_error = _try_meta()
    herblens: dict[str, Any] = {"reachable": meta is not None, "message": meta_error}
    if meta is not None:
        herblens.update(
            {
                "backend": meta.get("backend"),
                "embedding_model": meta.get("embedding_model"),
                "code": meta.get("code"),
                "knowledge": {
                    "fingerprint": meta["knowledge"]["fingerprint"],
                    "eligible_count": meta["knowledge"]["eligible_count"],
                },
                "trace": meta.get("trace"),
            }
        )
    trace_dir = Path(settings.QUALITY_TRACE_DIR)
    return {
        "herblens": herblens,
        "trace_dir": str(trace_dir),
        "trace_dir_exists": trace_dir.is_dir(),
        "local_dir": str(settings.QUALITY_LOCAL_DIR),
        "dataset_dir": str(settings.QUALITY_DATASET_DIR),
    }


@api("GET")
def traces_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    bundles, malformed = traces.load_bundles()
    items = [traces.summarize(b) for b in bundles]
    phase = request.GET.get("phase", "")
    signal = request.GET.get("signal", "")
    if phase:
        items = [i for i in items if phase in i["phases"]]
    if signal:
        items = [i for i in items if signal in i["signals"]]
    return {
        "traces": items[:300],
        "total": len(items),
        "malformed_lines": malformed,
        "trace_dir": str(settings.QUALITY_TRACE_DIR),
        "signal_definitions": {code: {"layer": d[0], "label": d[1]} for code, d in traces.SIGNAL_DEFINITIONS.items()},
    }


@api("GET")
def trace_detail_view(request: HttpRequest, body: dict[str, Any], trace_id: str) -> dict[str, Any]:
    storage.check_id(trace_id)
    bundle = traces.find_bundle(trace_id)
    if bundle is None:
        raise storage.NotFound(f"trace {trace_id}")
    meta, meta_error = _try_meta()
    current = traces.current_fingerprints(meta)
    return {
        "bundle": bundle,
        "signals": traces.compute_signals(bundle, current),
        "evidence": traces.evidence_items(bundle, current),
        "knowledge_available": meta is not None,
        "meta_error": meta_error,
    }
