"""Django ASGI async views separating Formal Account Mode and Stateless Temporary Mode."""

from __future__ import annotations

import json
import re
from typing import Any

from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth import login, logout
from django.db import transaction
from django.http import HttpRequest, JsonResponse, StreamingHttpResponse
from django.views.decorators.csrf import csrf_exempt
from pydantic import ValidationError

from accounts.models import Account, LoginIdentity
from agent_runtime.conversation_service import (
    ChatRuntimeService,
    create_account_session,
    get_account_session_context,
    get_account_session_snapshot,
    get_or_update_account_preferences,
    list_account_sessions,
)
from agent_runtime.schemas import validate_attachments_payload
from agent_runtime.skill_loader import load_skill
from agent_runtime.streaming import (
    SessionBusyError,
    SessionNotFoundError,
    sanitize_error_for_client,
)
from agent_runtime.temporary_service import (
    MAX_USER_MESSAGE_CHARS,
    TemporaryChatService,
    TemporaryInputValidationError,
    validate_temporary_request_body,
)


_SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,100}$")
_SKILL_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DEV_SLOT_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
MAX_USER_INSTRUCTIONS_CHARS = 2000

_ALLOWED_FORMAL_CHAT_KEYS = frozenset(
    {
        "session_id",
        "message",
        "attachments",
        "start_skill",
        "confirm_skill_offer",
        "request_convergence",
        "generate_report",
        "stop_consultation",
        "force_report",
    }
)


def _parse_json_object(request: HttpRequest) -> tuple[dict[str, Any] | None, JsonResponse | None]:
    if not request.body:
        return {}, None
    try:
        parsed = json.loads(request.body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None, JsonResponse({"error": "Invalid JSON body"}, status=400)
    if not isinstance(parsed, dict):
        return None, JsonResponse({"error": "JSON payload must be an object"}, status=400)
    return parsed, None


def _parse_bool_flag(body: dict[str, Any], key: str) -> tuple[bool, str | None]:
    raw = body.get(key, False)
    if isinstance(raw, bool):
        return raw, None
    return False, f"{key} must be a JSON boolean"


async def resolve_authenticated_account(request: HttpRequest) -> Account | None:
    """Resolve authenticated, active `accounts.Account` for Formal Mode endpoints."""
    if hasattr(request, "auser"):
        user = await request.auser()
    else:
        user = await sync_to_async(lambda: getattr(request, "user", None), thread_sensitive=True)()

    if user is None or not getattr(user, "is_authenticated", False):
        return None
    if not isinstance(user, Account):
        return None
    if not user.is_active or user.status != Account.Status.ACTIVE:
        return None
    return user


@csrf_exempt
async def sessions_collection_view(request: HttpRequest) -> JsonResponse:
    """`GET / POST /api/sessions/` — Account-authenticated session listing and creation."""
    account = await resolve_authenticated_account(request)
    if account is None:
        return JsonResponse(
            {"code": "authentication_required", "error": "Formal session APIs require an authenticated Account."},
            status=401,
        )

    if request.method == "GET":
        rows = await list_account_sessions(account=account)
        return JsonResponse(
            {"sessions": rows},
            json_dumps_params={"ensure_ascii": False},
        )

    if request.method != "POST":
        return JsonResponse({"error": "GET or POST required"}, status=405)

    body, err_resp = _parse_json_object(request)
    if err_resp is not None or body is None:
        return err_resp  # type: ignore[return-value]

    raw_title = body.get("title", "")
    if not isinstance(raw_title, str):
        return JsonResponse({"error": "title must be a string"}, status=400)

    # Default is ordinary chat (`active_skill=""`). Optional explicit Skill entry is validated.
    raw_skill = body.get("active_skill", "")
    if raw_skill is None:
        raw_skill = ""
    if not isinstance(raw_skill, str):
        return JsonResponse({"error": "active_skill must be a string"}, status=400)
    active_skill = raw_skill.strip()
    if active_skill:
        if not _SKILL_NAME_RE.match(active_skill):
            return JsonResponse({"error": "invalid active_skill"}, status=400)
        try:
            await sync_to_async(load_skill, thread_sensitive=True)(active_skill)
        except (ValueError, FileNotFoundError):
            return JsonResponse({"error": f"unknown skill: {active_skill}"}, status=400)

    session = await create_account_session(
        account=account,
        title=raw_title,
        active_skill=active_skill,
    )
    return JsonResponse(
        {
            "session_id": session.session_id,
            "account_id": str(account.account_id),
            "title": session.title,
            "active_skill": session.active_skill,
            "stage": session.stage,
            "active_consultation_seq": session.active_consultation_seq,
        },
        status=201,
        json_dumps_params={"ensure_ascii": False},
    )


async def session_detail_view(request: HttpRequest, session_id: str) -> JsonResponse:
    """`GET /api/sessions/<session_id>/` — Inspect Account-owned session state & artifacts."""
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)

    account = await resolve_authenticated_account(request)
    if account is None:
        return JsonResponse(
            {"code": "authentication_required", "error": "Authentication required."},
            status=401,
        )

    snapshot = await get_account_session_snapshot(session_id, account=account)
    if snapshot is None:
        return JsonResponse({"error": "session not found"}, status=404)
    return JsonResponse(snapshot, json_dumps_params={"ensure_ascii": False})


async def session_context_view(request: HttpRequest, session_id: str) -> JsonResponse:
    """`GET /api/sessions/<session_id>/context/` — Inspect atomic ChatContextItems & source links."""
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)

    account = await resolve_authenticated_account(request)
    if account is None:
        return JsonResponse(
            {"code": "authentication_required", "error": "Authentication required."},
            status=401,
        )

    ctx_snapshot = await get_account_session_context(session_id, account=account)
    if ctx_snapshot is None:
        return JsonResponse({"error": "session not found"}, status=404)
    return JsonResponse(ctx_snapshot, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
async def account_preferences_view(request: HttpRequest) -> JsonResponse:
    """`GET / PATCH / PUT /api/preferences/` — Manage Account L2 `user_instructions`."""
    account = await resolve_authenticated_account(request)
    if account is None:
        return JsonResponse(
            {"code": "authentication_required", "error": "Authentication required."},
            status=401,
        )

    if request.method == "GET":
        prefs = await get_or_update_account_preferences(account=account)
        return JsonResponse(prefs, json_dumps_params={"ensure_ascii": False})

    if request.method not in {"PATCH", "PUT"}:
        return JsonResponse({"error": "GET, PATCH, or PUT required"}, status=405)

    body, err_resp = _parse_json_object(request)
    if err_resp is not None or body is None:
        return err_resp  # type: ignore[return-value]

    unknown_keys = sorted(set(body.keys()) - {"user_instructions"})
    if unknown_keys:
        return JsonResponse(
            {"error": f"Unsupported preference fields in PR #4A: {', '.join(unknown_keys)}"},
            status=400,
        )

    raw_instructions = body.get("user_instructions")
    if not isinstance(raw_instructions, str):
        return JsonResponse({"error": "user_instructions must be a string"}, status=400)
    if len(raw_instructions) > MAX_USER_INSTRUCTIONS_CHARS:
        return JsonResponse(
            {"error": f"user_instructions exceeds {MAX_USER_INSTRUCTIONS_CHARS} characters"},
            status=400,
        )

    prefs = await get_or_update_account_preferences(
        account=account,
        user_instructions=raw_instructions,
    )
    return JsonResponse(prefs, json_dumps_params={"ensure_ascii": False})


@csrf_exempt
async def chat_stream_view(request: HttpRequest) -> StreamingHttpResponse | JsonResponse:
    """`POST /api/chat/stream/` — Account-authenticated persistent Main Graph SSE endpoint."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    account = await resolve_authenticated_account(request)
    if account is None:
        return JsonResponse(
            {"code": "authentication_required", "error": "Formal chat requires an authenticated Account."},
            status=401,
        )

    if not request.body:
        return JsonResponse({"error": "JSON body required"}, status=400)
    body, err_resp = _parse_json_object(request)
    if err_resp is not None or body is None:
        return err_resp  # type: ignore[return-value]

    unexpected = sorted(set(body.keys()) - _ALLOWED_FORMAL_CHAT_KEYS)
    if unexpected:
        return JsonResponse(
            {"error": f"Unsupported or untrusted request fields: {', '.join(unexpected)}"},
            status=400,
        )

    raw_session_id = body.get("session_id")
    session_id: str | None = None
    if raw_session_id is not None:
        if not isinstance(raw_session_id, str):
            return JsonResponse({"error": "session_id must be a string when provided"}, status=400)
        stripped_sid = raw_session_id.strip()
        if stripped_sid:
            if not _SESSION_ID_RE.match(stripped_sid):
                return JsonResponse(
                    {"error": "session_id must be 1-100 URL-safe characters"},
                    status=400,
                )
            session_id = stripped_sid

    raw_message = body.get("message")
    if not isinstance(raw_message, str) or not raw_message.strip():
        return JsonResponse({"error": "message must be a non-empty string"}, status=400)
    user_message = raw_message.strip()
    if len(user_message) > MAX_USER_MESSAGE_CHARS:
        return JsonResponse(
            {"error": f"message exceeds maximum length of {MAX_USER_MESSAGE_CHARS} characters"},
            status=400,
        )

    try:
        attachments = validate_attachments_payload(body.get("attachments"))
    except (ValueError, ValidationError) as exc:
        return JsonResponse({"error": f"invalid attachments: {exc}"}, status=400)

    raw_start_skill = body.get("start_skill", "")
    if raw_start_skill is None:
        raw_start_skill = ""
    if not isinstance(raw_start_skill, str):
        return JsonResponse({"error": "start_skill must be a string"}, status=400)
    start_skill = raw_start_skill.strip()
    if start_skill:
        if not _SKILL_NAME_RE.match(start_skill):
            return JsonResponse({"error": "invalid start_skill"}, status=400)
        try:
            await sync_to_async(load_skill, thread_sensitive=True)(start_skill)
        except (ValueError, FileNotFoundError):
            return JsonResponse({"error": f"unknown skill: {start_skill}"}, status=400)

    raw_confirm = body.get("confirm_skill_offer")
    if raw_confirm is not None and not isinstance(raw_confirm, bool):
        return JsonResponse({"error": "confirm_skill_offer must be a boolean"}, status=400)

    flags: dict[str, bool] = {}
    for flag_name in ("request_convergence", "generate_report", "stop_consultation", "force_report"):
        parsed, err = _parse_bool_flag(body, flag_name)
        if err is not None:
            return JsonResponse({"error": err}, status=400)
        flags[flag_name] = parsed

    service = ChatRuntimeService()
    try:
        session, lock_token, user_instructions, active_items = await service.acquire_turn_session(
            account=account,
            session_id=session_id,
        )
    except SessionNotFoundError:
        return JsonResponse({"error": "session not found"}, status=404)
    except SessionBusyError as exc:
        return JsonResponse(sanitize_error_for_client(exc), status=409)
    except Exception as exc:
        return JsonResponse(sanitize_error_for_client(exc), status=500)

    stream = service.stream_turn(
        account=account,
        session=session,
        lock_token=lock_token,
        user_message=user_message,
        user_instructions=user_instructions,
        active_context_items=active_items,
        attachments_meta=attachments,
        start_skill=start_skill,
        confirm_skill_offer=raw_confirm,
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


@csrf_exempt
async def temporary_chat_stream_view(request: HttpRequest) -> StreamingHttpResponse | JsonResponse:
    """`POST /api/chat/temporary/stream/` — Stateless, zero-persistence SSE chat endpoint."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    if not request.body:
        return JsonResponse({"error": "JSON body required"}, status=400)
    body, err_resp = _parse_json_object(request)
    if err_resp is not None or body is None:
        return err_resp  # type: ignore[return-value]

    try:
        validated = validate_temporary_request_body(body)
    except TemporaryInputValidationError as exc:
        return JsonResponse(
            {"code": exc.code, "error": str(exc)},
            status=400,
            json_dumps_params={"ensure_ascii": False},
        )

    service = TemporaryChatService()
    stream = service.stream_temporary_turn(validated_request=validated)
    response = StreamingHttpResponse(stream, content_type="text/event-stream; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    response["X-Accel-Buffering"] = "no"
    response["X-HerbLens-Temporary"] = "1"
    return response


@sync_to_async(thread_sensitive=True)
def _get_or_create_dev_account_and_login(request: HttpRequest, *, slot: str) -> Account:
    identifier = f"dev-{slot.lower()}@herblens.local"
    with transaction.atomic():
        identity = (
            LoginIdentity.objects.select_related("account")
            .filter(provider=LoginIdentity.Provider.EMAIL, identifier=identifier)
            .first()
        )
        if identity is not None and identity.account.is_usable_account:
            account = identity.account
        else:
            label = "本地体验账户" if slot.lower() == "default" else f"本地测试账户 ({slot})"
            account = Account.objects.create_user(display_name=label)
            if identity is not None:
                identity.delete()
            LoginIdentity.objects.create(
                account=account,
                provider=LoginIdentity.Provider.EMAIL,
                identifier=identifier,
            )
    login(request, account, backend="django.contrib.auth.backends.ModelBackend")
    return account


async def auth_session_view(request: HttpRequest) -> JsonResponse:
    """`GET /api/auth/session/` — Inspect current Django Session Auth status without DB writes."""
    if request.method != "GET":
        return JsonResponse({"error": "GET required"}, status=405)

    account = await resolve_authenticated_account(request)
    return JsonResponse(
        {
            "authenticated": account is not None,
            "account": (
                {
                    "account_id": str(account.account_id),
                    "display_name": account.display_name,
                }
                if account is not None
                else None
            ),
            "dev_session_enabled": bool(settings.DEBUG),
        },
        json_dumps_params={"ensure_ascii": False},
    )


@csrf_exempt
async def auth_dev_login_view(request: HttpRequest) -> JsonResponse:
    """`POST /api/auth/dev-login/` — Establish standard Django Session Auth in local DEBUG mode."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    if not settings.DEBUG:
        return JsonResponse(
            {
                "code": "dev_login_disabled",
                "error": "Development session bootstrap is disabled when DEBUG is False.",
            },
            status=403,
        )

    body, err_resp = _parse_json_object(request)
    if err_resp is not None or body is None:
        return err_resp  # type: ignore[return-value]

    raw_slot = body.get("slot", "default")
    if not isinstance(raw_slot, str) or not _DEV_SLOT_RE.match(raw_slot.strip()):
        return JsonResponse({"error": "slot must be 1-32 URL-safe characters"}, status=400)

    account = await _get_or_create_dev_account_and_login(request, slot=raw_slot.strip())
    return JsonResponse(
        {
            "authenticated": True,
            "account": {
                "account_id": str(account.account_id),
                "display_name": account.display_name,
            },
            "dev_session_enabled": True,
        },
        json_dumps_params={"ensure_ascii": False},
    )


@csrf_exempt
async def auth_logout_view(request: HttpRequest) -> JsonResponse:
    """`POST /api/auth/logout/` — Clear current Django Session Auth cookie."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    await sync_to_async(logout, thread_sensitive=True)(request)
    return JsonResponse(
        {
            "authenticated": False,
            "account": None,
            "dev_session_enabled": bool(settings.DEBUG),
        }
    )
