"""Problem records: AI-assisted or manual diagnosis of one retrieval trace, reviewed by a human.

Diagnosis and Badcase are one object. Status flow:
pending_review -> rejected, or pending_review -> badcase_open -> resolved / wont_fix.
Only a human adoption (as-is or with changes) turns a record into a Badcase. The AI only proposes;
it never edits code, knowledge or methodology. Root causes are hypotheses with a way to verify them.

Context sent to the analysis model is limited to the single trace, its signals, the knowledge
catalog (titles and summaries) and the current bodies of entries involved in that trace. Real
records sent to a remote model require a preview and an explicit confirmation bound to the exact
payload hash. Original-document local text is never included.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from qe import herblens, llm, storage, traces
from qe.evaluation import Conflict
from qe.herblens import HerbLensError, HerbLensUnavailable

TAXONOMY: dict[str, dict[str, str]] = {
    "retrieval": {
        "no_retrieval": "模型没有检索",
        "empty_result": "检索为空",
        "missed_existing": "库中存在但未检出（过滤 / 门控 / 截断）",
        "noise": "噪音",
        "redundant": "重复或低价值检索",
    },
    "evidence_delivery": {
        "no_body": "没有取得正文（只看到出处标签或文献元数据）",
        "insufficient_content": "内容不足（关键证据不在交给模型的内容中）",
    },
    "citation": {
        "citation_mismatch": "引用不匹配（未通过校验被剔除）",
        "unsupported_citation": "引用不支持结论",
    },
    "knowledge_base": {
        "coverage_gap": "覆盖缺口",
        "curation_boundary": "整理或摘录边界不当",
    },
    "other": {
        "infrastructure": "基础设施异常",
        "no_issue": "无问题",
    },
}
LAYER_LABELS = {
    "retrieval": "检索",
    "evidence_delivery": "证据提供",
    "citation": "引用",
    "knowledge_base": "知识库",
    "other": "其他",
}
STATUS_LABELS = {
    "pending_review": "待审核",
    "rejected": "已驳回",
    "badcase_open": "Badcase · 待解决",
    "resolved": "已解决",
    "wont_fix": "不修复",
}
TRANSITIONS = {
    "pending_review": {"rejected", "badcase_open"},
    "badcase_open": {"resolved", "wont_fix"},
}
MAX_ENTRY_CHARS = 6000

Layer = Literal["retrieval", "evidence_delivery", "citation", "knowledge_base", "other"]


class EvidenceNote(BaseModel):
    model_config = ConfigDict(extra="ignore")
    ref: str = Field(default="", max_length=200, description="事件 ID、信号代码或知识条目 ID")
    observation: str = Field(min_length=1, max_length=1000)


class RootCause(BaseModel):
    model_config = ConfigDict(extra="ignore")
    hypothesis: str = Field(min_length=1, max_length=1000)
    verification: str = Field(min_length=1, max_length=1000, description="如何验证这个假设")


class Suggestion(BaseModel):
    model_config = ConfigDict(extra="ignore")
    action: str = Field(min_length=1, max_length=1000)
    expected_effect: str = Field(default="", max_length=1000)


class Diagnosis(BaseModel):
    """Structured diagnosis; used for AI output, manual records and reviewed final versions."""

    model_config = ConfigDict(extra="ignore")
    layer: Layer
    problem_type: str
    summary: str = Field(min_length=1, max_length=500)
    evidence: list[EvidenceNote] = Field(default_factory=list)
    root_cause_hypotheses: list[RootCause] = Field(default_factory=list)
    suggestions: list[Suggestion] = Field(default_factory=list)
    uncertainty: str = Field(default="", max_length=1000)
    notes: str = Field(default="", max_length=2000)

    @model_validator(mode="after")
    def _known_type(self) -> "Diagnosis":
        if self.problem_type not in TAXONOMY[self.layer]:
            raise ValueError(f"问题类型 {self.problem_type!r} 不属于层级 {self.layer}")
        return self


# --------------------------------------------------------------------------- context


def _canonical_hash(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def _involved_entries(bundle: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for call in bundle["calls"]:
        if call.get("tool") == "search_shared_knowledge":
            ids += [h["knowledge_id"] for h in call.get("hits", [])]
            ids += [c["knowledge_id"] for c in call.get("candidates", []) if c.get("outcome") == "cut_by_limit"]
            ids += list(call.get("processing", {}).get("excluded_by_filters", []))
        elif call.get("tool") == "get_knowledge":
            ids.append(call.get("request", {}).get("knowledge_id", ""))
    return list(dict.fromkeys(i for i in ids if i))


def _call_view(call: dict[str, Any]) -> dict[str, Any]:
    keep = ("event_id", "phase", "tool", "request", "processing", "candidates", "result", "empty_reason", "citations_added")
    view = {k: call[k] for k in keep if k in call}
    view["delivered_chars"] = call.get("delivered", {}).get("chars")
    if "hits" in call:
        view["hits"] = [
            {k: h.get(k) for k in ("rank", "knowledge_id", "title", "score", "source_labels", "excerpt")}
            for h in call["hits"]
        ]
    return view


def build_context(trace_id: str) -> dict[str, Any]:
    bundle = traces.find_bundle(storage.check_id(trace_id))
    if bundle is None:
        raise storage.NotFound(f"trace {trace_id}")
    client = herblens.get_client()
    meta = client.meta()
    current = traces.current_fingerprints(meta)

    entries = []
    for kid in _involved_entries(bundle):
        try:
            detail = client.knowledge(kid)
        except (HerbLensUnavailable, HerbLensError):
            detail = None
        if detail is None:
            entries.append({"knowledge_id": kid, "available": False})
            continue
        content = detail.get("content", "")
        entries.append(
            {
                "knowledge_id": kid,
                "available": True,
                "title": detail.get("title"),
                "eligible": detail.get("eligible"),
                "current_content": content[:MAX_ENTRY_CHARS],
                "truncated": len(content) > MAX_ENTRY_CHARS,
            }
        )

    all_bundles, _ = traces.load_bundles()
    related = []
    for summary in bundle.get("related_traces", []):
        other = next((b for b in all_bundles if b["trace_id"] == summary["trace_id"]), None)
        if other is None:
            continue
        related.append(
            {
                "trace_id": other["trace_id"],
                "phases": other["phases"],
                "calls": [
                    {
                        "phase": c.get("phase"),
                        "tool": c.get("tool"),
                        "hit_ids": [h["knowledge_id"] for h in c.get("hits", [])],
                        "citations_added": c.get("citations_added", []),
                    }
                    for c in other["calls"]
                ],
            }
        )

    outcome = bundle.get("outcome")
    payload = {
        "trace": {
            "trace_id": bundle["trace_id"],
            "data_class": bundle["data_class"],
            "phases": bundle["phases"],
            "consultation_seq": bundle["consultation_seq"],
            "calls": [_call_view(c) for c in bundle["calls"]],
            "convergence_outcome": {k: v for k, v in outcome.items() if k not in {"schema", "session_ref", "event_id"}}
            if outcome
            else None,
        },
        "earlier_turns_same_consultation": related,
        "signals": traces.compute_signals(bundle, current),
        "evidence_restoration": traces.evidence_items(bundle, current),
        "knowledge_catalog": [
            {k: e.get(k) for k in ("knowledge_id", "title", "summary", "entry_type", "topics", "eligible")}
            for e in meta.get("knowledge", {}).get("entries", [])
        ],
        "involved_entries_current": entries,
    }
    return {"bundle": bundle, "payload": payload, "payload_sha256": _canonical_hash(payload)}


def preview(trace_id: str) -> dict[str, Any]:
    built = build_context(trace_id)
    data_class = built["bundle"]["data_class"]
    return {
        "trace_id": trace_id,
        "data_class": data_class,
        "llm": llm.status(),
        "requires_confirmation": data_class == "real" and not llm.is_local(),
        "payload": built["payload"],
        "payload_sha256": built["payload_sha256"],
        "payload_chars": len(json.dumps(built["payload"], ensure_ascii=False)),
    }


DIAGNOSIS_SYSTEM_PROMPT = """你是 RAG 检索质量分析员，分析一轮中医问诊系统的检索记录，判断检索链路是否有问题。
只依据给出的记录、可疑信号、知识条目目录和相关条目当前正文分析，不评价中医专业方法论本身，不提出修改问诊方法、提示词中专业规则或医学结论的建议。
注意区分四个层次：检索到了什么（候选与命中）、实际交给模型的内容（摘录或整条正文）、模型引用了什么、引用是否通过校验。引用通过校验只说明出处被检索到过，不说明它支持结论。
可疑信号（如重复检索、阶段 3 未检索）只是提示，需要结合记录判断是否真的有问题；也可以判断为无问题。
根因只能写成待验证的假设，并给出可操作的验证方法（例如用哪个查询直接调用检索、对比哪个条目的摘录）。
问题分类（layer / problem_type）只能从下列取值中选择：
{taxonomy}
只输出一个 JSON 对象，字段：
{{"layer": "...", "problem_type": "...", "summary": "一句话问题描述",
"evidence": [{{"ref": "事件 ID / 信号代码 / 条目 ID", "observation": "观察到的事实"}}],
"root_cause_hypotheses": [{{"hypothesis": "...", "verification": "..."}}],
"suggestions": [{{"action": "...", "expected_effect": "..."}}],
"uncertainty": "判断的不确定性与缺失信息",
"notes": "其他补充（可为空）"}}"""


def _taxonomy_text() -> str:
    lines = []
    for layer, types in TAXONOMY.items():
        lines.append(f"- {layer}（{LAYER_LABELS[layer]}）：" + "；".join(f"{k}={v}" for k, v in types.items()))
    return "\n".join(lines)


# --------------------------------------------------------------------------- records


def _new_finding(bundle: dict[str, Any], *, source: str, diagnosis: dict[str, Any], extra: dict[str, Any]) -> dict:
    finding_id = storage.new_id("fd")
    now = storage.now_iso()
    snapshot = {key: bundle.get(key) for key in ("trace_id", "started_at", "data_class", "phases", "consultation_seq", "calls", "outcome")}
    finding = {
        "finding_id": finding_id,
        "trace_id": bundle["trace_id"],
        "data_class": bundle["data_class"],
        "created_at": now,
        "updated_at": now,
        "status": "pending_review",
        "source": source,
        "diagnosis": diagnosis,
        "review": None,
        "resolution": None,
        "draft_id": None,
        "trace_snapshot": snapshot,
        "signals_snapshot": traces.compute_signals(bundle),
        "history": [{"at": now, "action": "created", "to": "pending_review", "note": source}],
        **extra,
    }
    storage.save_object("findings", finding_id, finding)
    return finding


def diagnose(trace_id: str, confirm_payload_sha256: str | None) -> dict[str, Any]:
    if not llm.configured():
        raise ValueError("未配置质量分析模型，可改为手动记录问题")
    built = build_context(trace_id)
    bundle = built["bundle"]
    if bundle["data_class"] == "real" and not llm.is_local():
        if not confirm_payload_sha256:
            raise Conflict("真实记录发往远端分析模型前，需要先预览并确认本次发送的内容。")
        if confirm_payload_sha256 != built["payload_sha256"]:
            raise Conflict("待发送内容在预览后发生了变化，请重新预览并确认。")
    system = DIAGNOSIS_SYSTEM_PROMPT.format(taxonomy=_taxonomy_text())
    answer = llm.chat_json(system, json.dumps(built["payload"], ensure_ascii=False), purpose="diagnosis")
    try:
        diagnosis = Diagnosis.model_validate(answer)
    except ValidationError as exc:
        raise llm.LLMError(f"模型输出不符合诊断结构：{exc.errors()[0].get('msg', '')}") from exc
    cfg = llm.config()
    return _new_finding(
        bundle,
        source="ai",
        diagnosis=diagnosis.model_dump(),
        extra={
            "analysis": {
                "model": cfg.get("model"),
                "provider": cfg.get("provider"),
                "local_model": llm.is_local(),
                "payload_sha256": built["payload_sha256"],
                "confirmed_remote_send": bundle["data_class"] == "real" and not llm.is_local(),
                "generated_at": storage.now_iso(),
            }
        },
    )


def create_manual(trace_id: str, content: dict[str, Any]) -> dict[str, Any]:
    bundle = traces.find_bundle(storage.check_id(trace_id))
    if bundle is None:
        raise storage.NotFound(f"trace {trace_id}")
    diagnosis = Diagnosis.model_validate(content)
    return _new_finding(bundle, source="manual", diagnosis=diagnosis.model_dump(), extra={"analysis": None})


def _transition(finding: dict[str, Any], target: str, action: str, note: str = "") -> None:
    current = finding["status"]
    if target not in TRANSITIONS.get(current, set()):
        raise Conflict(f"问题记录当前为“{STATUS_LABELS[current]}”，不能变为“{STATUS_LABELS[target]}”")
    now = storage.now_iso()
    finding["status"] = target
    finding["updated_at"] = now
    finding["history"].append({"at": now, "action": action, "from": current, "to": target, "note": note})


def review(finding_id: str, decision: str, comment: str = "", final: dict[str, Any] | None = None) -> dict[str, Any]:
    finding = storage.load_object("findings", finding_id)
    if decision == "rejected":
        _transition(finding, "rejected", "review", comment)
        final_diagnosis = None
    elif decision == "adopted":
        final_diagnosis = finding["diagnosis"]
        _transition(finding, "badcase_open", "review", comment)
    elif decision == "adopted_with_changes":
        if not final:
            raise ValueError("修改后采纳需要提供修改后的诊断内容")
        final_diagnosis = Diagnosis.model_validate(final).model_dump()
        _transition(finding, "badcase_open", "review", comment)
    else:
        raise ValueError(f"未知审核结论：{decision}")
    finding["review"] = {
        "decision": decision,
        "comment": comment,
        "reviewed_at": finding["updated_at"],
        "final": final_diagnosis,
    }
    storage.save_object("findings", finding_id, finding)
    return finding


def resolve(finding_id: str, status: str, note: str = "", run_id: str | None = None) -> dict[str, Any]:
    if status not in {"resolved", "wont_fix"}:
        raise ValueError("只能标记为已解决或不修复")
    finding = storage.load_object("findings", finding_id)
    if run_id:
        storage.load_object("runs", storage.check_id(run_id))
    _transition(finding, status, "resolve", note)
    finding["resolution"] = {"status": status, "note": note, "run_id": run_id, "at": finding["updated_at"]}
    storage.save_object("findings", finding_id, finding)
    return finding


def list_findings(status: str = "", trace_id: str = "") -> list[dict[str, Any]]:
    items = []
    for f in storage.list_objects("findings"):
        if status and f.get("status") != status:
            continue
        if trace_id and f.get("trace_id") != trace_id:
            continue
        shown = (f.get("review") or {}).get("final") or f.get("diagnosis") or {}
        items.append(
            {
                "finding_id": f["finding_id"],
                "trace_id": f["trace_id"],
                "data_class": f.get("data_class"),
                "status": f["status"],
                "source": f.get("source"),
                "created_at": f.get("created_at"),
                "updated_at": f.get("updated_at"),
                "layer": shown.get("layer"),
                "problem_type": shown.get("problem_type"),
                "summary": shown.get("summary"),
                "draft_id": f.get("draft_id"),
            }
        )
    items.sort(key=lambda f: f.get("created_at") or "", reverse=True)
    return items


def by_trace() -> dict[str, list[str]]:
    index: dict[str, list[str]] = {}
    for f in storage.list_objects("findings"):
        index.setdefault(f.get("trace_id", ""), []).append(f.get("status", ""))
    return index
