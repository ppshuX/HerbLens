"""Django ASGI async views exposing SSE consultation streaming and session inspection."""

from __future__ import annotations

import json
import re

from asgiref.sync import sync_to_async
from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

from agent_runtime.conversation_service import ConsultationService, get_session_snapshot
from agent_runtime.skill_loader import load_skill
from agent_runtime.streaming import SessionBusyError, sanitize_error_for_client


_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _parse_bool_flag(body: dict, key: str) -> tuple[bool, str | None]:
    raw = body.get(key, False)
    if isinstance(raw, bool):
        return raw, None
    return False, f"{key} must be a JSON boolean"


@csrf_exempt
async def chat_stream_view(request: HttpRequest) -> StreamingHttpResponse | JsonResponse:
    """Async Django SSE endpoint for HerbLens multi-turn TCM consultations."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    try:
        body = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({"error": "Invalid JSON body"}, status=400)

    if not isinstance(body, dict):
        return JsonResponse({"error": "JSON payload must be an object"}, status=400)

    raw_session_id = body.get("session_id")
    raw_message = body.get("message")
    raw_skill_name = body.get("skill_name", "inquire-tree")

    if not isinstance(raw_session_id, str) or not _SESSION_ID_RE.match(raw_session_id.strip()):
        return JsonResponse(
            {"error": "session_id must be 1-100 URL-safe characters (letters, digits, '_', '-')"},
            status=400,
        )
    if not isinstance(raw_message, str) or not raw_message.strip():
        return JsonResponse({"error": "message must be a non-empty string"}, status=400)
    if not isinstance(raw_skill_name, str) or not _SKILL_NAME_RE.match(raw_skill_name.strip()):
        return JsonResponse({"error": "invalid skill_name"}, status=400)

    session_id = raw_session_id.strip()
    user_message = raw_message.strip()
    skill_name = raw_skill_name.strip()

    flags: dict[str, bool] = {}
    for flag_name in ("request_convergence", "generate_report", "stop_consultation", "force_report"):
        parsed, err = _parse_bool_flag(body, flag_name)
        if err is not None:
            return JsonResponse({"error": err}, status=400)
        flags[flag_name] = parsed

    try:
        await sync_to_async(load_skill, thread_sensitive=True)(skill_name)
    except (ValueError, FileNotFoundError):
        return JsonResponse({"error": f"unknown skill: {skill_name}"}, status=400)

    service = ConsultationService()
    try:
        session = await service.acquire_turn_session(session_id, skill_name)
    except SessionBusyError as exc:
        return JsonResponse(sanitize_error_for_client(exc), status=409)
    except Exception as exc:
        return JsonResponse(sanitize_error_for_client(exc), status=500)

    stream = service.stream_turn(
        session=session,
        user_message=user_message,
        request_convergence=flags["request_convergence"],
        generate_report=flags["generate_report"],
        stop_consultation=flags["stop_consultation"],
        force_report=flags["force_report"],
    )
    response = StreamingHttpResponse(stream, content_type="text/event-stream; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


async def session_detail_view(request: HttpRequest, session_id: str) -> JsonResponse:
    """Inspect persisted multi-turn session state, references, citations, and reports."""
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)
    snapshot = await get_session_snapshot(session_id)
    if snapshot is None:
        return JsonResponse({"error": "session not found"}, status=404)
    return JsonResponse(snapshot, json_dumps_params={"ensure_ascii": False})
