"""Retrieval evaluation: run dataset cases through the real HerbLens retrieval API and judge them.

Each evidence point is judged as delivered (inside an excerpt actually handed to the model),
body_only (only in the full entry body of a returned source) or missing; only acceptable sources
count. Literal phrase matching is a screening step. When the analysis model is enabled it judges
semantically, and every AI judgment must quote text that can be found where it claims; otherwise
that point falls back to the screening result and the case is flagged for human review.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from pathlib import Path
from statistics import mean
from typing import Any

from django.conf import settings

from qe import dataset, herblens, llm, storage
from qe.herblens import HerbLensError, HerbLensUnavailable

logger = logging.getLogger(__name__)

# Bump whenever judging rules change, so comparisons can tell judge changes from retrieval changes.
JUDGE_VERSION = "evidence-judge-v1"
VERDICT_SCORE = {"pass": 2, "partial": 1, "fail": 0}
POINT_RANK = {"delivered": 2, "body_only": 1, "missing": 0}
_NORMALIZE_RE = re.compile(r"[\s*`>|]+")

_active_runs: set[str] = set()
_runs_lock = threading.Lock()


class Conflict(RuntimeError):
    """The request conflicts with the current state (stale HerbLens server, run already active)."""


def normalize(text: str) -> str:
    """Drop whitespace and Markdown emphasis/table marks so phrases match across formatting."""
    return _NORMALIZE_RE.sub("", text or "")


def find_phrase(text: str, phrases: list[str]) -> str | None:
    haystack = normalize(text)
    for phrase in phrases:
        if normalize(phrase) and normalize(phrase) in haystack:
            return phrase
    return None


# --------------------------------------------------------------------------- judging


def rule_points(case: dataset.EvalCase, hits: list[dict[str, Any]], source_bodies: dict[str, str | None]) -> list[dict]:
    acceptable = [h for h in hits if h["knowledge_id"] in case.acceptable_sources]
    points = []
    for point in case.evidence_points:
        status, source, matched = "missing", None, None
        for hit in acceptable:
            found = find_phrase(hit.get("excerpt", ""), point.phrases)
            if found:
                status, source, matched = "delivered", hit["knowledge_id"], found
                break
        if status == "missing":
            for hit in acceptable:
                found = find_phrase(hit.get("content", ""), point.phrases)
                if found:
                    status, source, matched = "body_only", hit["knowledge_id"], found
                    break
        missing_reason = None
        if status == "missing":
            missing_reason = _missing_reason(case, point.phrases, source_bodies)
        points.append(
            {
                "point_id": point.point_id,
                "description": point.description,
                "required": point.required,
                "rule_status": status,
                "rule_source": source,
                "rule_phrase": matched,
                "missing_reason": missing_reason,
            }
        )
    return points


def _missing_reason(case: dataset.EvalCase, phrases: list[str], source_bodies: dict[str, str | None]) -> str:
    """Auxiliary hint only: is the evidence in an acceptable source that retrieval did not return?"""
    bodies = [source_bodies.get(kid) for kid in case.acceptable_sources]
    if any(body is not None and find_phrase(body, phrases) for body in bodies):
        return "not_retrieved"
    if all(body is not None for body in bodies):
        return "not_found_literally"
    return "unknown"


def verdict(case: dataset.EvalCase, points: list[dict], hits: list[dict], key: str) -> str:
    if case.expectation == "empty":
        return "pass" if not hits else "fail"
    if not any(h["knowledge_id"] in case.acceptable_sources for h in hits):
        return "fail"
    required = [p[key] for p in points if p["required"]]
    if all(status == "delivered" for status in required):
        return "pass"
    if any(status in {"delivered", "body_only"} for status in required):
        return "partial"
    return "fail"


AI_SYSTEM_PROMPT = """你是检索质量评测员，判断每个关键证据点是否由检索结果提供给了模型。
只依据下面给出的文本判断，不要用自己的医学知识补全或推断。
状态定义：
- delivered：证据点的意思完整出现在某个来源的「摘录」中（摘录是实际交给模型的内容）；
- body_only：摘录中没有或不完整，但完整出现在该来源的「条目正文」中；
- missing：摘录和正文都没有，或只有片段、不足以支持该证据点。
语义等价即可，不要求字面一致；但必须给出 quote：从对应文本中逐字复制的一段原文（不超过 80 字，不要改写、不要加省略号）。delivered 的 quote 必须来自摘录，body_only 的 quote 必须来自正文；missing 时 quote 为空字符串。
只输出 JSON 对象：{"points":[{"point_id":"...","status":"delivered|body_only|missing","source":"知识条目 ID 或 null","quote":"...","reason":"一句话理由"}]}"""


def ai_points(case: dataset.EvalCase, hits: list[dict[str, Any]], points: list[dict]) -> None:
    """Fill ai_* fields in place. Raises llm errors to the caller."""
    acceptable = [h for h in hits if h["knowledge_id"] in case.acceptable_sources]
    payload = {
        "query": case.request.query,
        "evidence_points": [
            {"point_id": p.point_id, "description": p.description, "reference_phrases": p.phrases}
            for p in case.evidence_points
        ],
        "sources": [
            {
                "knowledge_id": h["knowledge_id"],
                "title": h.get("title", ""),
                "excerpt": h.get("excerpt", ""),
                "content": h.get("content", ""),
            }
            for h in acceptable
        ],
    }
    answer = llm.chat_json(AI_SYSTEM_PROMPT, json.dumps(payload, ensure_ascii=False), purpose="evaluation")
    by_id = {item.get("point_id"): item for item in answer.get("points", []) if isinstance(item, dict)}
    hits_by_id = {h["knowledge_id"]: h for h in acceptable}
    for point in points:
        item = by_id.get(point["point_id"])
        status = item.get("status") if item else None
        source = item.get("source") if item else None
        quote = str(item.get("quote") or "") if item else ""
        verified = False
        if status == "missing":
            verified = True
        elif status in {"delivered", "body_only"} and source in hits_by_id and normalize(quote):
            field = "excerpt" if status == "delivered" else "content"
            verified = normalize(quote) in normalize(hits_by_id[source].get(field, ""))
        point.update(
            {
                "ai_status": status if status in POINT_RANK else None,
                "ai_source": source if status != "missing" else None,
                "ai_quote": quote,
                "ai_reason": str(item.get("reason") or "") if item else "模型未返回该证据点",
                "ai_verified": verified,
            }
        )


def evaluate_case(case: dataset.EvalCase, client: Any, use_ai: bool, source_bodies: dict[str, str | None]) -> dict:
    base = {
        "case_id": case.case_id,
        "title": case.title,
        "category": case.category,
        "case_type": case.case_type,
        "expectation": case.expectation,
        "review_status": case.review.status,
        "request": case.request.model_dump(),
    }
    try:
        response = client.search(
            case.request.query, topics=case.request.topics, limit=case.request.limit, include_content=True
        )
    except (HerbLensUnavailable, HerbLensError) as exc:
        return {**base, "verdict": "error", "error": str(exc), "points": [], "hits": [], "metrics": {}}

    hits = response["result"]["hits"]
    for kid in case.acceptable_sources:
        if kid not in source_bodies:
            source_bodies[kid] = _fetch_body(client, kid)
    points = rule_points(case, hits, source_bodies)
    rule_verdict = verdict(case, points, hits, "rule_status")

    judge, ai_error = "rule", None
    if use_ai and case.expectation == "evidence" and points:
        try:
            ai_points(case, hits, points)
            judge = "ai"
        except (llm.LLMUnavailable, llm.LLMBudgetExceeded, llm.LLMError) as exc:
            ai_error = str(exc)
    for point in points:
        if judge == "ai" and point.get("ai_verified") and point.get("ai_status"):
            point["status"], point["source"] = point["ai_status"], point["ai_source"]
            point["disagrees_with_rule"] = point["ai_status"] != point["rule_status"]
        else:
            point["status"], point["source"] = point["rule_status"], point["rule_source"]
            if judge == "ai":
                point["fallback_to_rule"] = True
    final_verdict = verdict(case, points, hits, "status")
    screening_only = case.expectation == "evidence" and (
        judge == "rule" or any(p.get("fallback_to_rule") for p in points)
    )

    acceptable_ranks = [h["rank"] for h in hits if h["knowledge_id"] in case.acceptable_sources]
    return {
        **base,
        "verdict": final_verdict,
        "rule_verdict": rule_verdict,
        "judge": judge,
        "screening_only": screening_only,
        "ai_error": ai_error,
        "error": None,
        "points": points,
        "hits": [
            {
                "rank": h["rank"],
                "knowledge_id": h["knowledge_id"],
                "title": h.get("title", ""),
                "score": h.get("score"),
                "acceptable": h["knowledge_id"] in case.acceptable_sources,
                "excerpt": h.get("excerpt", ""),
                "excerpt_chars": len(h.get("excerpt", "")),
                "content_chars": len(h.get("content", "")),
                "content_sha256": h.get("content_sha256"),
            }
            for h in hits
        ],
        "empty_reason": response["result"].get("empty_reason"),
        "metrics": {
            "latency_ms": response.get("latency_ms"),
            "hit_count": len(hits),
            "acceptable_hit_count": len(acceptable_ranks),
            "first_acceptable_rank": min(acceptable_ranks) if acceptable_ranks else None,
            "noise_count": len(hits) - len(acceptable_ranks),
        },
    }


def _fetch_body(client: Any, knowledge_id: str) -> str | None:
    try:
        detail = client.knowledge(knowledge_id)
    except (HerbLensUnavailable, HerbLensError):
        return None
    return detail.get("content") if detail else ""


def summarize(results: list[dict]) -> dict[str, Any]:
    counts = {key: sum(1 for r in results if r["verdict"] == key) for key in ("pass", "partial", "fail", "error")}
    judged = [r for r in results if r["verdict"] != "error"]
    evidence = [r for r in judged if r["expectation"] == "evidence"]
    gaps = [r for r in judged if r["expectation"] == "empty"]
    hit_total = sum(r["metrics"]["hit_count"] for r in evidence)
    first_ranks = [r["metrics"]["first_acceptable_rank"] for r in evidence if r["metrics"]["first_acceptable_rank"]]
    points = [p for r in evidence for p in r["points"] if p["required"]]
    latencies = [r["metrics"]["latency_ms"] for r in judged if r["metrics"].get("latency_ms") is not None]
    by_category: dict[str, dict[str, int]] = {}
    for r in results:
        bucket = by_category.setdefault(r["category"], {"pass": 0, "partial": 0, "fail": 0, "error": 0})
        bucket[r["verdict"]] += 1
    return {
        "total": len(results),
        **counts,
        "screening_only": sum(1 for r in judged if r.get("screening_only")),
        "ai_judged": sum(1 for r in judged if r.get("judge") == "ai"),
        "ai_errors": sum(1 for r in judged if r.get("ai_error")),
        "ai_rule_disagreements": sum(1 for r in judged if r.get("judge") == "ai" and r["verdict"] != r["rule_verdict"]),
        "unreviewed_cases": sum(1 for r in results if r.get("review_status") != "approved"),
        "required_points": {
            "total": len(points),
            "delivered": sum(1 for p in points if p["status"] == "delivered"),
            "body_only": sum(1 for p in points if p["status"] == "body_only"),
            "missing": sum(1 for p in points if p["status"] == "missing"),
        },
        "aux": {
            "mean_latency_ms": round(mean(latencies), 2) if latencies else None,
            "mean_hits": round(hit_total / len(evidence), 2) if evidence else None,
            "noise_rate": round(sum(r["metrics"]["noise_count"] for r in evidence) / hit_total, 3) if hit_total else None,
            "acceptable_top1_rate": round(sum(1 for x in first_ranks if x == 1) / len(evidence), 3) if evidence else None,
            "mean_first_acceptable_rank": round(mean(first_ranks), 2) if first_ranks else None,
            "gap_cases_with_hits": sum(1 for r in gaps if r["metrics"]["hit_count"]),
        },
        "by_category": by_category,
    }


# --------------------------------------------------------------------------- runs


def _environment(meta: dict[str, Any]) -> dict[str, Any]:
    code = meta.get("code", {})
    return {
        "git_commit": code.get("git", {}).get("commit"),
        "product_dirty": code.get("git", {}).get("product_dirty"),
        "retrieval_fingerprint_startup": code.get("retrieval_fingerprint_startup"),
        "retrieval_fingerprint_current": code.get("retrieval_fingerprint_current"),
        "server_matches_disk": code.get("server_matches_disk"),
        "knowledge_fingerprint": meta.get("knowledge", {}).get("fingerprint"),
        "knowledge_eligible_count": meta.get("knowledge", {}).get("eligible_count"),
        "retrieval_backend": meta.get("backend"),
        "embedding_model": meta.get("embedding_model"),
        "index": meta.get("index"),
        "retrieval_config": meta.get("retrieval_defaults"),
    }


def baseline_path() -> Path:
    return Path(settings.QUALITY_LOCAL_DIR) / "baseline.json"


def get_baseline_id() -> str | None:
    path = baseline_path()
    if not path.is_file():
        return None
    try:
        return storage.read_json(path).get("run_id")
    except (OSError, json.JSONDecodeError):
        return None


def set_baseline(run_id: str) -> dict[str, Any]:
    run = load_run(run_id)
    if run["status"] != "completed":
        raise Conflict("只有已完成的评测运行可以设为基线")
    storage.write_json(baseline_path(), {"run_id": run_id, "set_at": storage.now_iso()})
    return {"baseline_run_id": run_id}


def load_run(run_id: str) -> dict[str, Any]:
    run = storage.load_object("runs", run_id)
    if run.get("status") == "running" and run_id not in _active_runs:
        run["status"] = "interrupted"
        run["error"] = "Quality 后端在运行过程中停止，本次结果不完整"
        storage.save_object("runs", run_id, run)
    return run


def list_runs() -> list[dict[str, Any]]:
    keys = ("run_id", "label", "status", "created_at", "finished_at", "experiment", "judge", "summary", "progress", "error")
    runs = []
    for run in storage.list_objects("runs"):
        if run.get("status") == "running" and run.get("run_id") not in _active_runs:
            run = load_run(run["run_id"])
        item = {key: run.get(key) for key in keys}
        item["dataset_sha256"] = run.get("dataset", {}).get("sha256")
        item["git_commit"] = run.get("environment", {}).get("git_commit")
        runs.append(item)
    runs.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    return runs


def create_run(
    *,
    label: str = "",
    question: str = "",
    hypothesis: str = "",
    baseline_run_id: str | None = None,
    use_ai: bool = False,
    allow_stale: bool = False,
    case_ids: list[str] | None = None,
) -> dict[str, Any]:
    loaded = dataset.load_dataset()
    if loaded["errors"]:
        raise ValueError(f"评测集有 {len(loaded['errors'])} 个无效案例，请先修正：{loaded['errors'][0]}")
    cases = loaded["cases"]
    if case_ids:
        unknown = set(case_ids) - {c.case_id for c in cases}
        if unknown:
            raise ValueError(f"未知案例：{'、'.join(sorted(unknown))}")
        cases = [c for c in cases if c.case_id in set(case_ids)]
    if not cases:
        raise ValueError("评测集为空")
    if use_ai and not llm.configured():
        raise ValueError("未配置质量分析模型，无法启用 AI 语义评价")
    if baseline_run_id:
        load_run(storage.check_id(baseline_run_id))
    else:
        baseline_run_id = get_baseline_id()

    meta = herblens.get_client().meta()
    environment = _environment(meta)
    if not environment["server_matches_disk"] and not allow_stale:
        raise Conflict("HerbLens 检索代码在服务启动后被修改，请重启 HerbLens 后再评测（或明确选择仍然运行）。")

    run_id = storage.new_id("run")
    run = {
        "run_id": run_id,
        "label": label.strip() or "未命名评测",
        "status": "running",
        "created_at": storage.now_iso(),
        "finished_at": None,
        "experiment": {"question": question.strip(), "hypothesis": hypothesis.strip(), "baseline_run_id": baseline_run_id},
        "environment": environment,
        "environment_after": None,
        "stale_server_allowed": bool(allow_stale and not environment["server_matches_disk"]),
        "dataset": {
            "dataset_id": loaded["meta"].dataset_id,
            "version": loaded["meta"].version,
            "sha256": loaded["sha256"],
            "case_count": len(cases),
            "subset": bool(case_ids),
        },
        "judge": {
            "version": JUDGE_VERSION,
            "mode": "rule+ai" if use_ai else "rule",
            "model": llm.config()["model"] if use_ai else None,
        },
        "progress": {"done": 0, "total": len(cases)},
        "summary": None,
        "results": [],
        "warnings": [],
        "error": None,
    }
    with _runs_lock:
        if _active_runs:
            raise Conflict("已有评测正在运行，请等待其完成")
        _active_runs.add(run_id)
    storage.save_object("runs", run_id, run)
    if getattr(settings, "QUALITY_RUN_SYNC", False):
        _execute(run, cases, use_ai)
    else:
        threading.Thread(target=_execute, args=(run, cases, use_ai), daemon=True, name=f"qe-{run_id}").start()
    return run


def _execute(run: dict[str, Any], cases: list[dataset.EvalCase], use_ai: bool) -> None:
    run_id = run["run_id"]
    try:
        client = herblens.get_client()
        source_bodies: dict[str, str | None] = {}
        for case in cases:
            run["results"].append(evaluate_case(case, client, use_ai, source_bodies))
            run["progress"]["done"] += 1
            storage.save_object("runs", run_id, run)
        try:
            run["environment_after"] = _environment(client.meta())
        except (HerbLensUnavailable, HerbLensError):
            run["warnings"].append("评测结束后无法再次读取 HerbLens 版本信息")
        after = run["environment_after"] or {}
        for key in ("knowledge_fingerprint", "retrieval_fingerprint_current", "git_commit"):
            if after and after.get(key) != run["environment"].get(key):
                run["warnings"].append(f"评测期间 {key} 发生变化，结果可能混合了两个版本")
        if run["stale_server_allowed"]:
            run["warnings"].append("运行时 HerbLens 服务仍是修改前的检索代码，结果不代表磁盘上的代码")
        run["summary"] = summarize(run["results"])
        run["status"] = "completed"
    except Exception as exc:  # A crashed run must still be persisted as failed.
        logger.exception("Evaluation run %s failed", run_id)
        run["status"] = "failed"
        run["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        run["finished_at"] = storage.now_iso()
        try:
            storage.save_object("runs", run_id, run)
        finally:
            # Always release the slot, otherwise every later run is refused until a restart.
            with _runs_lock:
                _active_runs.discard(run_id)


# --------------------------------------------------------------------------- comparison


def compare(base_id: str, target_id: str) -> dict[str, Any]:
    base, target = load_run(base_id), load_run(target_id)
    if base.get("status") != "completed" or target.get("status") != "completed":
        raise Conflict("只能对比两次已完成的评测运行")
    base_results = {r["case_id"]: r for r in base.get("results", [])}
    target_results = {r["case_id"]: r for r in target.get("results", [])}
    order = list(target_results) + [cid for cid in base_results if cid not in target_results]

    cases = []
    for cid in order:
        b, t = base_results.get(cid), target_results.get(cid)
        if b is None or t is None:
            change = "added" if b is None else "removed"
        elif "error" in (b["verdict"], t["verdict"]):
            change = "error"
        else:
            delta = VERDICT_SCORE[t["verdict"]] - VERDICT_SCORE[b["verdict"]]
            change = "improved" if delta > 0 else "regressed" if delta < 0 else "unchanged"
        b_hits = [h["knowledge_id"] for h in (b or {}).get("hits", [])]
        t_hits = [h["knowledge_id"] for h in (t or {}).get("hits", [])]
        b_points = {p["point_id"]: p["status"] for p in (b or {}).get("points", [])}
        point_changes = [
            {"point_id": p["point_id"], "description": p["description"], "before": b_points.get(p["point_id"]), "after": p["status"]}
            for p in (t or {}).get("points", [])
            if b_points.get(p["point_id"]) != p["status"]
        ]
        cases.append(
            {
                "case_id": cid,
                "title": (t or b)["title"],
                "category": (t or b)["category"],
                "before": b["verdict"] if b else None,
                "after": t["verdict"] if t else None,
                "change": change,
                "hits_before": b_hits,
                "hits_after": t_hits,
                "hits_changed": b_hits != t_hits,
                "excerpt_changed": [
                    h["knowledge_id"]
                    for h in (t or {}).get("hits", [])
                    if any(
                        bh["knowledge_id"] == h["knowledge_id"] and bh["excerpt"] != h["excerpt"]
                        for bh in (b or {}).get("hits", [])
                    )
                ],
                "point_changes": point_changes,
            }
        )

    env_keys = (
        "git_commit",
        "product_dirty",
        "retrieval_fingerprint_current",
        "knowledge_fingerprint",
        "retrieval_backend",
        "embedding_model",
    )
    env_diff = {
        key: {"before": base["environment"].get(key), "after": target["environment"].get(key)}
        for key in env_keys
        if base["environment"].get(key) != target["environment"].get(key)
    }
    warnings = []
    if base["dataset"]["sha256"] != target["dataset"]["sha256"]:
        warnings.append("两次运行的评测集内容不同，结论变化可能来自案例修改")
    if base["judge"] != target["judge"]:
        warnings.append("两次运行的评价方式不同（初筛 / AI / 判定规则版本），结论变化可能来自评价方式")
    return {
        "base": {k: base.get(k) for k in ("run_id", "label", "created_at", "summary", "judge", "dataset")},
        "target": {k: target.get(k) for k in ("run_id", "label", "created_at", "summary", "judge", "dataset")},
        "environment_diff": env_diff,
        "warnings": warnings,
        "counts": {
            key: sum(1 for c in cases if c["change"] == key)
            for key in ("improved", "regressed", "unchanged", "added", "removed", "error")
        },
        "cases": cases,
    }
