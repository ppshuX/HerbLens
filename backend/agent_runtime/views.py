"""Django ASGI async views exposing SSE consultation streaming and session inspection."""

from __future__ import annotations

import json
import re

from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

from agent_runtime.conversation_service import ConsultationService, get_session_snapshot
from agent_runtime.streaming import SessionBusyError, sanitize_error_for_client


_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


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

    session_id = str(body.get("session_id", "")).strip()
    user_message = str(body.get("message", "")).strip()
    skill_name = str(body.get("skill_name", "inquire-tree")).strip() or "inquire-tree"
    request_convergence = bool(body.get("request_convergence", False))
    generate_report = bool(body.get("generate_report", False))
    stop_consultation = bool(body.get("stop_consultation", False))
    force_report = bool(body.get("force_report", False))

    if not session_id or not _SESSION_ID_RE.match(session_id):
        return JsonResponse(
            {"error": "session_id must be 1-100 URL-safe characters (letters, digits, '_', '-')"},
            status=400,
        )
    if not _SKILL_NAME_RE.match(skill_name):
        return JsonResponse({"error": "invalid skill_name"}, status=400)
    if not user_message:
        return JsonResponse({"error": "message is required"}, status=400)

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
        request_convergence=request_convergence,
        generate_report=generate_report,
        stop_consultation=stop_consultation,
        force_report=force_report,
    )
    response = StreamingHttpResponse(stream, content_type="text/event-stream; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    return response


async def session_detail_view(_request: HttpRequest, session_id: str) -> JsonResponse:
    """Inspect persisted multi-turn session state, references, citations, and reports."""
    snapshot = await get_session_snapshot(session_id)
    if snapshot is None:
        return JsonResponse({"error": "session not found"}, status=404)
    return JsonResponse(snapshot, json_dumps_params={"ensure_ascii": False})
