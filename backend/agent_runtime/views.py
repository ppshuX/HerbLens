"""Django ASGI async views exposing owner-scoped session creation, SSE streaming, and inspection."""

from __future__ import annotations

import json
import re

from asgiref.sync import sync_to_async
from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt

from agent_runtime.conversation_service import (
    ConsultationService,
    create_owned_session,
    get_session_snapshot,
)
from agent_runtime.skill_loader import load_skill
from agent_runtime.streaming import (
    SessionBusyError,
    SessionNotFoundError,
    sanitize_error_for_client,
)


_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _parse_bool_flag(body: dict, key: str) -> tuple[bool, str | None]:
    raw = body.get(key, False)
    if isinstance(raw, bool):
        return raw, None
    return False, f"{key} must be a JSON boolean"


async def resolve_request_owner_key(request: HttpRequest, *, create_anon: bool) -> str | None:
    """Bind consultation ownership to authenticated Django user or browser Django session."""
    if hasattr(request, "auser"):
        user = await request.auser()
    else:
        user = await sync_to_async(lambda: getattr(request, "user", None), thread_sensitive=True)()

    if user is not None and getattr(user, "is_authenticated", False):
        return f"user:{user.pk}"

    session_obj = getattr(request, "session", None)
    if session_obj is None:
        return None

    session_key = session_obj.session_key
    if not session_key:
        if not create_anon:
            return None
        await session_obj.acreate()
        session_key = session_obj.session_key

    return f"anon:{session_key}" if session_key else None


@csrf_exempt
async def create_session_view(request: HttpRequest) -> JsonResponse:
    """Issue a new server-generated consultation session bound to the caller's identity."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    body: dict = {}
    if request.body:
        try:
            parsed = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return JsonResponse({"error": "Invalid JSON body"}, status=400)
        if not isinstance(parsed, dict):
            return JsonResponse({"error": "JSON payload must be an object"}, status=400)
        body = parsed

    raw_skill_name = body.get("skill_name", "inquire-tree")
    if not isinstance(raw_skill_name, str) or not _SKILL_NAME_RE.match(raw_skill_name.strip()):
        return JsonResponse({"error": "invalid skill_name"}, status=400)
    skill_name = raw_skill_name.strip()

    try:
        await sync_to_async(load_skill, thread_sensitive=True)(skill_name)
    except (ValueError, FileNotFoundError):
        return JsonResponse({"error": f"unknown skill: {skill_name}"}, status=400)

    owner_key = await resolve_request_owner_key(request, create_anon=True)
    if not owner_key:
        return JsonResponse({"error": "unable to establish session identity"}, status=500)

    session = await create_owned_session(owner_key=owner_key, skill_name=skill_name)
    return JsonResponse(
        {
            "session_id": session.session_id,
            "skill_name": session.skill_name,
            "stage": session.stage,
        },
        status=201,
        json_dumps_params={"ensure_ascii": False},
    )


@csrf_exempt
async def chat_stream_view(request: HttpRequest) -> StreamingHttpResponse | JsonResponse:
    """Async Django SSE endpoint for owner-scoped HerbLens multi-turn TCM consultations."""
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

    session_id: str | None = None
    if raw_session_id is not None:
        if not isinstance(raw_session_id, str):
            return JsonResponse({"error": "session_id must be a string when provided"}, status=400)
        stripped_sid = raw_session_id.strip()
        if stripped_sid:
            if not _SESSION_ID_RE.match(stripped_sid):
                return JsonResponse(
                    {"error": "session_id must be 1-100 URL-safe characters (letters, digits, '_', '-')"},
                    status=400,
                )
            session_id = stripped_sid

    if not isinstance(raw_message, str) or not raw_message.strip():
        return JsonResponse({"error": "message must be a non-empty string"}, status=400)
    if not isinstance(raw_skill_name, str) or not _SKILL_NAME_RE.match(raw_skill_name.strip()):
        return JsonResponse({"error": "invalid skill_name"}, status=400)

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

    owner_key = await resolve_request_owner_key(request, create_anon=(session_id is None))
    if not owner_key:
        return JsonResponse({"error": "session not found"}, status=404)

    service = ConsultationService()
    try:
        session, lock_token = await service.acquire_turn_session(
            owner_key=owner_key,
            session_id=session_id,
            skill_name=skill_name,
        )
    except SessionNotFoundError:
        return JsonResponse({"error": "session not found"}, status=404)
    except SessionBusyError as exc:
        return JsonResponse(sanitize_error_for_client(exc), status=409)
    except Exception as exc:
        return JsonResponse(sanitize_error_for_client(exc), status=500)

    stream = service.stream_turn(
        session=session,
        lock_token=lock_token,
        user_message=user_message,
        request_convergence=flags["request_convergence"],
        generate_report=flags["generate_report"],
        stop_consultation=flags["stop_consultation"],
        force_report=flags["force_report"],
    )
    response = StreamingHttpResponse(stream, content_type="text/event-stream; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    response["X-HerbLens-Session-Id"] = session.session_id
    return response


async def session_detail_view(request: HttpRequest, session_id: str) -> JsonResponse:
    """Inspect persisted multi-turn session state ONLY for the owning user/browser session."""
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)

    owner_key = await resolve_request_owner_key(request, create_anon=False)
    if not owner_key:
        return JsonResponse({"error": "session not found"}, status=404)

    snapshot = await get_session_snapshot(session_id, owner_key=owner_key)
    if snapshot is None:
        return JsonResponse({"error": "session not found"}, status=404)
    return JsonResponse(snapshot, json_dumps_params={"ensure_ascii": False})
