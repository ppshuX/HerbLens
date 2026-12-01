"""Turning Badcases into evaluation cases, and human review of dataset cases.

A draft is generated deterministically from the Badcase and its trace snapshot, stored locally
(Git-ignored), and edited by a human. Real query text is never recorded, so drafts from real
records start without a query; every promoted case must be rewritten as synthetic content and
confirmed as such. Promotion writes into the Git-tracked dataset with review status approved.
"""

from __future__ import annotations

from typing import Any

from pydantic import ValidationError

from qe import dataset, storage
from qe.evaluation import Conflict

CATEGORY_BY_LAYER = {
    "retrieval": "badcase_retrieval",
    "evidence_delivery": "badcase_evidence_delivery",
    "citation": "badcase_citation",
    "knowledge_base": "badcase_knowledge_base",
    "other": "badcase_other",
}


def _validation_errors(case: dict[str, Any]) -> list[str]:
    try:
        dataset.EvalCase.model_validate(case)
    except ValidationError as exc:
        return [
            f"{'.'.join(str(p) for p in err['loc']) or '案例'}：{str(err['msg']).removeprefix('Value error, ')}"
            for err in exc.errors()
        ]
    return []


def _pick_search(calls: list[dict[str, Any]]) -> dict[str, Any] | None:
    searches = [c for c in calls if c.get("tool") == "search_shared_knowledge"]
    stage3 = [c for c in searches if c.get("phase") == "convergence"]
    return (stage3 or searches or [None])[-1]


def make_draft(finding_id: str) -> dict[str, Any]:
    finding = storage.load_object("findings", finding_id)
    if finding["status"] not in {"badcase_open", "resolved"}:
        raise Conflict("只有已采纳的 Badcase 才能生成评测案例草稿")
    if finding.get("draft_id"):
        return storage.load_object("drafts", finding["draft_id"])

    final = (finding.get("review") or {}).get("final") or finding.get("diagnosis") or {}
    calls = finding["trace_snapshot"].get("calls", [])
    search = _pick_search(calls) or {}
    request = search.get("request", {})
    synthetic = finding.get("data_class") == "synthetic"
    sources = []
    for call in calls:
        sources += [h["knowledge_id"] for h in call.get("hits", [])]
        if call.get("tool") == "get_knowledge" and call.get("result", {}).get("found"):
            sources.append(call["request"]["knowledge_id"])
    suffix = finding_id.split("-", 1)[1].lower()
    case = {
        "case_id": f"bc-{suffix}"[:64],
        "title": (final.get("summary") or "由 Badcase 生成的案例")[:60],
        "category": CATEGORY_BY_LAYER.get(final.get("layer", ""), "badcase_other"),
        "case_type": "standard",
        "expectation": "evidence",
        "request": {
            "query": request.get("query", "") if synthetic else "",
            "topics": request.get("topics") or None,
            "limit": request.get("limit") or 3,
        },
        "acceptable_sources": list(dict.fromkeys(sources)),
        "evidence_points": [],
        "origin": {
            "kind": "badcase",
            "finding_id": finding_id,
            "note": "由 Badcase 生成的草稿；须改写为不含真实健康信息的合成内容",
        },
        "review": {"status": "pending", "reviewed_at": None, "note": ""},
        "notes": "；".join(
            x
            for x in [
                f"问题：{final.get('summary', '')}",
                *[f"根因假设：{h.get('hypothesis', '')}" for h in final.get("root_cause_hypotheses", [])[:2]],
            ]
            if x
        ),
    }
    draft_id = storage.new_id("dr")
    now = storage.now_iso()
    draft = {
        "draft_id": draft_id,
        "finding_id": finding_id,
        "data_class": finding.get("data_class"),
        "status": "draft",
        "created_at": now,
        "updated_at": now,
        "case": case,
        "validation_errors": _validation_errors(case),
        "todo": [
            "改写或补写检索请求，使之为合成内容" if not synthetic else "确认检索请求不含真实健康信息",
            "补充至少一个必需证据点（说明 + 原文短语）",
            "核对可接受来源",
        ],
        "promoted_case_id": None,
    }
    storage.save_object("drafts", draft_id, draft)
    finding["draft_id"] = draft_id
    finding["history"].append({"at": now, "action": "draft_created", "note": draft_id})
    storage.save_object("findings", finding_id, finding)
    return draft


def update_draft(draft_id: str, case: dict[str, Any]) -> dict[str, Any]:
    draft = storage.load_object("drafts", draft_id)
    if draft["status"] != "draft":
        raise Conflict("草稿已转为正式案例，不能再修改")
    if not isinstance(case, dict):
        raise ValueError("case 必须是 JSON 对象")
    draft["case"] = case
    draft["validation_errors"] = _validation_errors(case)
    draft["updated_at"] = storage.now_iso()
    storage.save_object("drafts", draft_id, draft)
    return draft


def _approved_review(note: str) -> dict[str, Any]:
    return {"status": "approved", "reviewed_at": storage.now_iso(), "note": note or "人工审核：确认为合成内容"}


def promote_draft(draft_id: str, confirm_synthetic: bool, note: str = "") -> dict[str, Any]:
    draft = storage.load_object("drafts", draft_id)
    if draft["status"] != "draft":
        raise Conflict("草稿已转为正式案例")
    if not confirm_synthetic:
        raise ValueError("请确认案例已改写为合成内容、不含真实健康信息")
    errors = _validation_errors(draft["case"])
    if errors:
        raise ValueError(f"草稿未通过校验：{errors[0]}")
    case = dataset.EvalCase.model_validate({**draft["case"], "review": _approved_review(note)})
    if dataset.case_path(case.case_id).exists():
        raise Conflict(f"评测集中已存在案例 {case.case_id}，请修改 case_id")
    dataset.save_case(case)
    now = storage.now_iso()
    draft.update({"status": "promoted", "promoted_case_id": case.case_id, "updated_at": now})
    storage.save_object("drafts", draft_id, draft)
    finding_id = draft.get("finding_id")
    if finding_id:
        try:
            finding = storage.load_object("findings", finding_id)
        except storage.NotFound:
            finding = None
        if finding is not None:
            finding["case_id"] = case.case_id
            finding["history"].append({"at": now, "action": "case_promoted", "note": case.case_id})
            storage.save_object("findings", finding_id, finding)
    return {"draft": draft, "case": case.model_dump()}


def approve_case(case_id: str, confirm_synthetic: bool, note: str = "") -> dict[str, Any]:
    path = dataset.case_path(case_id)
    if not path.is_file():
        raise storage.NotFound(f"案例 {case_id}")
    if not confirm_synthetic:
        raise ValueError("请确认案例为合成内容、不含真实健康信息")
    case = dataset.EvalCase.model_validate(storage.read_json(path))
    if case.review.status == "approved":
        raise Conflict("案例已审核通过")
    case = case.model_copy(update={"review": dataset.CaseReview(**_approved_review(note))})
    dataset.save_case(case)
    return case.model_dump()


def list_drafts() -> list[dict[str, Any]]:
    drafts = storage.list_objects("drafts")
    drafts.sort(key=lambda d: d.get("created_at") or "", reverse=True)
    return drafts
