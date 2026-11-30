"""JSON API consumed by the Quality workbench frontend under /quality-api/."""

from __future__ import annotations

import json
from functools import wraps
from pathlib import Path
from typing import Any, Callable

from django.conf import settings
from django.http import HttpRequest, JsonResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from qe import curation, dataset, evaluation, findings, herblens, llm, storage, traces
from qe.herblens import HerbLensError, HerbLensUnavailable


def _json(payload: Any, status: int = 200) -> JsonResponse:
    return JsonResponse(payload, status=status, safe=False, json_dumps_params={"ensure_ascii": False})


def _error(code: str, message: str, status: int) -> JsonResponse:
    return _json({"error": code, "message": message}, status=status)


def _validation_message(exc: ValidationError) -> str:
    """Field path and reason for each error, without pydantic's documentation links."""
    parts = []
    for err in exc.errors()[:5]:
        loc = ".".join(str(p) for p in err.get("loc", ()))
        msg = str(err.get("msg", "")).removeprefix("Value error, ")
        parts.append(f"{loc}：{msg}" if loc else msg)
    return "；".join(parts) or "请求内容不符合要求"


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
            except evaluation.Conflict as exc:
                return _error("conflict", str(exc), 409)
            except llm.LLMBudgetExceeded as exc:
                return _error("llm_budget_exceeded", str(exc), 429)
            except (llm.LLMUnavailable, llm.LLMError) as exc:
                return _error("llm_error", str(exc), 502)
            except HerbLensUnavailable as exc:
                return _error("herblens_unavailable", str(exc), 503)
            except HerbLensError as exc:
                return _error("herblens_error", f"{exc}：{exc.payload}", 502)
            except ValidationError as exc:
                return _error("invalid_request", _validation_message(exc), 400)
            except ValueError as exc:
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
        "llm": llm.status(),
    }


@api("GET")
def traces_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    bundles, malformed = traces.load_bundles()
    meta, meta_error = _try_meta() if bundles else (None, "")
    current = traces.current_fingerprints(meta)
    items = [traces.summarize(b, current) for b in bundles]
    finding_index = findings.by_trace()
    for item in items:
        item["finding_statuses"] = finding_index.get(item["trace_id"], [])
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
        "knowledge_available": meta is not None,
        "meta_error": meta_error,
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


@api("GET")
def dataset_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    loaded = dataset.load_dataset()
    return {
        "meta": loaded["meta"].model_dump(),
        "sha256": loaded["sha256"],
        "directory": loaded["directory"],
        "errors": loaded["errors"],
        "cases": [case.model_dump() for case in loaded["cases"]],
    }


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="", max_length=80)
    question: str = Field(default="", max_length=1000)
    hypothesis: str = Field(default="", max_length=1000)
    baseline_run_id: str | None = None
    use_ai: bool = False
    allow_stale: bool = False
    case_ids: list[str] | None = None


@api("GET", "POST")
def runs_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    if request.method == "POST":
        params = RunRequest.model_validate(body)
        run = evaluation.create_run(**params.model_dump())
        return {"run_id": run["run_id"], "status": run["status"]}
    return {"runs": evaluation.list_runs(), "baseline_run_id": evaluation.get_baseline_id()}


@api("GET")
def run_detail_view(request: HttpRequest, body: dict[str, Any], run_id: str) -> dict[str, Any]:
    return {"run": evaluation.load_run(storage.check_id(run_id)), "baseline_run_id": evaluation.get_baseline_id()}


@api("POST")
def run_baseline_view(request: HttpRequest, body: dict[str, Any], run_id: str) -> dict[str, Any]:
    return evaluation.set_baseline(storage.check_id(run_id))


@api("GET")
def runs_compare_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    base, target = request.GET.get("base", ""), request.GET.get("target", "")
    return evaluation.compare(storage.check_id(base), storage.check_id(target))


# --------------------------------------------------------------------------- problem records


def _str(body: dict[str, Any], key: str, limit: int = 2000) -> str:
    value = body.get(key, "")
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f"{key} 必须是不超过 {limit} 字的字符串")
    return value


@api("GET")
def diagnosis_preview_view(request: HttpRequest, body: dict[str, Any], trace_id: str) -> dict[str, Any]:
    return findings.preview(trace_id)


@api("POST")
def diagnose_view(request: HttpRequest, body: dict[str, Any], trace_id: str) -> dict[str, Any]:
    confirm = body.get("confirm_payload_sha256")
    if confirm is not None and not isinstance(confirm, str):
        raise ValueError("confirm_payload_sha256 必须是字符串")
    return {"finding": findings.diagnose(trace_id, confirm)}


@api("POST")
def manual_finding_view(request: HttpRequest, body: dict[str, Any], trace_id: str) -> dict[str, Any]:
    return {"finding": findings.create_manual(trace_id, body)}


@api("GET")
def findings_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    return {
        "findings": findings.list_findings(request.GET.get("status", ""), request.GET.get("trace_id", "")),
        "taxonomy": findings.TAXONOMY,
        "layer_labels": findings.LAYER_LABELS,
        "status_labels": findings.STATUS_LABELS,
    }


@api("GET")
def finding_detail_view(request: HttpRequest, body: dict[str, Any], finding_id: str) -> dict[str, Any]:
    finding = storage.load_object("findings", storage.check_id(finding_id))
    return {"finding": finding, "trace_available": traces.find_bundle(finding["trace_id"]) is not None}


@api("POST")
def finding_review_view(request: HttpRequest, body: dict[str, Any], finding_id: str) -> dict[str, Any]:
    final = body.get("final")
    if final is not None and not isinstance(final, dict):
        raise ValueError("final 必须是 JSON 对象")
    return {
        "finding": findings.review(
            storage.check_id(finding_id), _str(body, "decision", 40), _str(body, "comment"), final
        )
    }


@api("POST")
def finding_resolve_view(request: HttpRequest, body: dict[str, Any], finding_id: str) -> dict[str, Any]:
    run_id = body.get("run_id") or None
    if run_id is not None and not isinstance(run_id, str):
        raise ValueError("run_id 必须是字符串")
    return {
        "finding": findings.resolve(storage.check_id(finding_id), _str(body, "status", 40), _str(body, "note"), run_id)
    }


@api("POST")
def finding_draft_view(request: HttpRequest, body: dict[str, Any], finding_id: str) -> dict[str, Any]:
    return {"draft": curation.make_draft(storage.check_id(finding_id))}


# --------------------------------------------------------------------------- case drafts and review


@api("GET")
def drafts_view(request: HttpRequest, body: dict[str, Any]) -> dict[str, Any]:
    return {"drafts": curation.list_drafts()}


@api("GET", "POST")
def draft_detail_view(request: HttpRequest, body: dict[str, Any], draft_id: str) -> dict[str, Any]:
    storage.check_id(draft_id)
    if request.method == "POST":
        return {"draft": curation.update_draft(draft_id, body.get("case"))}
    return {"draft": storage.load_object("drafts", draft_id)}


@api("POST")
def draft_promote_view(request: HttpRequest, body: dict[str, Any], draft_id: str) -> dict[str, Any]:
    return curation.promote_draft(
        storage.check_id(draft_id), body.get("confirm_synthetic") is True, _str(body, "note", 500)
    )


@api("POST")
def case_approve_view(request: HttpRequest, body: dict[str, Any], case_id: str) -> dict[str, Any]:
    return {
        "case": curation.approve_case(
            storage.check_id(case_id), body.get("confirm_synthetic") is True, _str(body, "note", 500)
        )
    }
