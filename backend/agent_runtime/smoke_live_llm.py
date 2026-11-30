"""Optional live-LLM smoke test runner (reads HERBLENS_LLM_* env vars; never auto-run in CI).

Runs three live end-to-end scenarios against real Django ASGI endpoints & real SQLite Knowledge DB
using server-issued owner-scoped sessions:
  1. Case A (痞满湿热方向): Opening -> Dynamic Inquiry + Knowledge Tool -> Stage 3 Convergence -> Stage 4 Report
  2. Case B (痞满饮食内停方向): Different Turn 2 answer -> verifies genuine branching -> Stage 3 + Stage 4 Report
  3. Emergency Interrupt: verifies immediate safety interrupt and zero regular report

Usage (set secrets only in your shell environment, never commit them):
  HERBLENS_LLM_PROVIDER=deepseek
  HERBLENS_LLM_BASE_URL=https://api.deepseek.com/v1
  HERBLENS_LLM_API_KEY=<your-key>
  HERBLENS_LLM_MODEL=deepseek-flash
  python backend/agent_runtime/smoke_live_llm.py
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "herblens_backend.settings")


def _parse_sse_bytes(raw: bytes) -> list[tuple[str, dict[str, Any]]]:
    text = raw.decode("utf-8")
    events: list[tuple[str, dict[str, Any]]] = []
    for block in text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = "message"
        data_line = "{}"
        for line in block.splitlines():
            if line.startswith("event: "):
                ev_name = line[7:].strip()
            elif line.startswith("data: "):
                data_line = line[6:].strip()
        events.append((ev_name, json.loads(data_line)))
    return events


async def _create_session(client) -> str:
    resp = await client.post(
        "/api/sessions/",
        data=json.dumps({"active_skill": "inquire-tree"}),
        content_type="application/json",
    )
    assert resp.status_code == 201, f"Failed to create session: {resp.status_code} {resp.content!r}"
    return json.loads(resp.content.decode("utf-8"))["session_id"]


async def _post_sse(client, payload: dict[str, Any]) -> tuple[int, list[tuple[str, dict[str, Any]]]]:
    resp = await client.post(
        "/api/chat/stream/",
        data=json.dumps(payload, ensure_ascii=False),
        content_type="application/json",
    )
    if resp.status_code != 200:
        return resp.status_code, [("http_error", json.loads(resp.content.decode("utf-8")))]
    chunks: list[bytes] = []
    async for chunk in resp.streaming_content:
        chunks.append(chunk if isinstance(chunk, bytes) else chunk.encode("utf-8"))
    return resp.status_code, _parse_sse_bytes(b"".join(chunks))


async def _run_live_scenarios() -> dict[str, Any]:
    from asgiref.sync import sync_to_async
    from django.test import AsyncClient
    from accounts.models import Account
    from agent_runtime.schemas import ConsultationReport, ConvergenceAssessment

    account = await sync_to_async(Account.objects.create_user)(display_name="SmokeTester")
    client = AsyncClient()
    await sync_to_async(client.force_login)(account)
    t0 = time.perf_counter()

    # ---------------------- Case A: Damp-Heat direction ----------------------
    sid_a = await _create_session(client)
    _, ev_a1 = await _post_sse(
        client,
        {"session_id": sid_a, "message": "我近两周饭后经常胃胀，想按规范做一次中医问诊。"},
    )
    text_a1 = "".join(p["text"] for name, p in ev_a1 if name == "delta")
    statuses_a1 = [p["label"] for name, p in ev_a1 if name == "status"]
    errors_a1 = [p for name, p in ev_a1 if name == "error"]

    _, ev_a2 = await _post_sse(
        client,
        {
            "session_id": sid_a,
            "message": "主要伴随口苦、大便黏滞不爽，吃油腻后胃胀更明显，平时有点怕热，没有胸痛或黑便，舌苔没仔细看过。请结合专业资料继续问诊。",
        },
    )
    text_a2 = "".join(p["text"] for name, p in ev_a2 if name == "delta")
    statuses_a2 = [p["label"] for name, p in ev_a2 if name == "status"]
    errors_a2 = [p for name, p in ev_a2 if name == "error"]

    _, ev_a3 = await _post_sse(
        client,
        {
            "session_id": sid_a,
            "message": "平时喝水偏喜凉饮，睡眠尚可，情绪偶尔烦躁，没有做过胃镜检查。今天就先到这里，请做收束判断并生成结构化问诊报告。",
            "generate_report": True,
            "force_report": True,
        },
    )
    errors_a3 = [p for name, p in ev_a3 if name == "error"]
    report_a_events = [p for name, p in ev_a3 if name == "report"]
    snap_a = json.loads((await client.get(f"/api/sessions/{sid_a}/")).content.decode("utf-8"))

    validated_conv_a = None
    validated_rep_a = None
    if report_a_events:
        validated_conv_a = ConvergenceAssessment.model_validate(report_a_events[0]["convergence_assessment"])
        validated_rep_a = ConsultationReport.model_validate(report_a_events[0]["report"])

    # ---------------------- Case B: Food Stagnation branch ----------------------
    sid_b = await _create_session(client)
    _, ev_b1 = await _post_sse(
        client,
        {"session_id": sid_b, "message": "我这两天饭后胃胀明显，想做一次中医问诊。"},
    )
    text_b1 = "".join(p["text"] for name, p in ev_b1 if name == "delta")

    _, ev_b2 = await _post_sse(
        client,
        {
            "session_id": sid_b,
            "message": "前天晚上聚餐暴饮暴食吃了很多油腻烧烤后开始的，现在频繁嗳腐吞酸、不想吃东西，排气后胃胀稍微舒服一点，没有口苦。",
        },
    )
    text_b2 = "".join(p["text"] for name, p in ev_b2 if name == "delta")
    statuses_b2 = [p["label"] for name, p in ev_b2 if name == "status"]
    errors_b2 = [p for name, p in ev_b2 if name == "error"]

    _, ev_b3 = await _post_sse(
        client,
        {
            "session_id": sid_b,
            "message": "没有发烧呕血黑便，大便比平时酸臭，没注意舌苔。信息先提供到这里，请做收束判断并生成报告。",
            "generate_report": True,
            "force_report": True,
        },
    )
    errors_b3 = [p for name, p in ev_b3 if name == "error"]
    report_b_events = [p for name, p in ev_b3 if name == "report"]
    snap_b = json.loads((await client.get(f"/api/sessions/{sid_b}/")).content.decode("utf-8"))

    validated_rep_b = None
    if report_b_events:
        validated_rep_b = ConsultationReport.model_validate(report_b_events[0]["report"])

    # ---------------------- Case C: Emergency Interrupt ----------------------
    sid_em = await _create_session(client)
    _, ev_em = await _post_sse(
        client,
        {
            "session_id": sid_em,
            "message": "突然剧烈胸痛伴大汗、呼吸困难，我该怎么办？",
            "generate_report": True,
        },
    )
    snap_em = json.loads((await client.get(f"/api/sessions/{sid_em}/")).content.decode("utf-8"))

    elapsed = round(time.perf_counter() - t0, 2)
    return {
        "model": os.environ.get("HERBLENS_LLM_MODEL", ""),
        "provider": os.environ.get("HERBLENS_LLM_PROVIDER", "openai_compatible"),
        "elapsed_sec": elapsed,
        "case_a": {
            "turn1_chars": len(text_a1),
            "turn1_statuses": statuses_a1,
            "turn1_preview": text_a1[:180],
            "turn2_chars": len(text_a2),
            "turn2_statuses": statuses_a2,
            "turn2_preview": text_a2[:180],
            "errors": errors_a1 + errors_a2 + errors_a3,
            "stage": snap_a["stage"],
            "message_count": snap_a["message_count"],
            "loaded_references": snap_a["loaded_references"],
            "citations_count": len(snap_a["citations"]),
            "citations_sample": snap_a["citations"][:4],
            "artifacts_count": len(snap_a["artifacts"]),
            "convergence_mode": validated_conv_a.convergence_mode if validated_conv_a else None,
            "report_candidates": (
                [f"{c.name} ({c.tendency_level})" for c in validated_rep_a.syndrome_analysis.candidate_directions]
                if validated_rep_a
                else []
            ),
            "report_palpation": validated_rep_a.four_diagnostics.palpation if validated_rep_a else None,
        },
        "case_b": {
            "turn1_chars": len(text_b1),
            "turn2_chars": len(text_b2),
            "turn2_statuses": statuses_b2,
            "turn2_preview": text_b2[:180],
            "errors": errors_b2 + errors_b3,
            "stage": snap_b["stage"],
            "message_count": snap_b["message_count"],
            "loaded_references": snap_b["loaded_references"],
            "citations_count": len(snap_b["citations"]),
            "artifacts_count": len(snap_b["artifacts"]),
            "report_candidates": (
                [f"{c.name} ({c.tendency_level})" for c in validated_rep_b.syndrome_analysis.candidate_directions]
                if validated_rep_b
                else []
            ),
            "report_palpation": validated_rep_b.four_diagnostics.palpation if validated_rep_b else None,
        },
        "emergency": {
            "stage": snap_em["stage"],
            "active_skill": snap_em["active_skill"],
            "last_emergency_reason": snap_em["last_emergency_reason"],
            "artifacts_count": len(snap_em["artifacts"]),
            "has_report_event": any(name == "report" for name, _ in ev_em),
        },
    }


def main() -> None:
    if not os.environ.get("HERBLENS_LLM_MODEL"):
        raise SystemExit("Set HERBLENS_LLM_MODEL (and HERBLENS_LLM_API_KEY / HERBLENS_LLM_BASE_URL) first.")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
        import django
        from django.conf import settings
        from django.core.management import call_command
        from django.db import connections

        django.setup()
        if "testserver" not in settings.ALLOWED_HOSTS:
            settings.ALLOWED_HOSTS = [*settings.ALLOWED_HOSTS, "testserver"]
        settings.DATABASES["default"]["NAME"] = Path(tmpdir) / "smoke_live.sqlite3"
        try:
            call_command("migrate", verbosity=0)

            from knowledge.management.commands.seed_piman_pilot import seed_piman_pilot_data

            seed_piman_pilot_data()
            summary = asyncio.run(_run_live_scenarios())
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        finally:
            connections.close_all()


if __name__ == "__main__":
    main()
