"""Quality analysis model: an OpenAI-compatible chat endpoint configured independently of HerbLens.

Used for evaluation semantic judgment and trace diagnosis. Every call counts against a daily limit
kept in QUALITY_LOCAL_DIR/usage; the slot is reserved before the request so failures still count.
"""

from __future__ import annotations

import ipaddress
import json
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from django.conf import settings
from django.utils import timezone

from qe import storage

_DEFAULT_BASE_URLS = {
    "deepseek": "https://api.deepseek.com/v1",
    "ollama": "http://127.0.0.1:11434/v1",
}
_LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}
_usage_lock = threading.Lock()
_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class LLMUnavailable(RuntimeError):
    """The analysis model is not configured."""


class LLMBudgetExceeded(RuntimeError):
    """Today's call limit has been reached."""


class LLMError(RuntimeError):
    """The model call failed or returned something that is not a JSON object."""


def config() -> dict[str, Any]:
    cfg = dict(settings.QUALITY_LLM)
    cfg["base_url"] = (cfg.get("base_url") or _DEFAULT_BASE_URLS.get(cfg.get("provider", ""), "")).rstrip("/")
    return cfg


def configured() -> bool:
    cfg = config()
    return bool(cfg["base_url"] and cfg["model"] and (cfg["api_key"] or is_local()))


def is_local() -> bool:
    """Ollama or any loopback endpoint counts as a local model: no per-record confirmation needed."""
    cfg = config()
    host = urllib.parse.urlsplit(cfg["base_url"]).hostname or ""
    if cfg.get("provider") == "ollama" or host in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _usage_path():
    return storage.local_dir("usage") / f"{timezone.localdate().isoformat()}.json"


def usage_today() -> int:
    path = _usage_path()
    if not path.is_file():
        return 0
    try:
        return int(storage.read_json(path).get("calls", 0))
    except (OSError, ValueError, json.JSONDecodeError):
        return 0


def _reserve(purpose: str) -> None:
    limit = int(config().get("daily_calls", 0))
    with _usage_lock:
        path = _usage_path()
        data = storage.read_json(path) if path.is_file() else {"calls": 0, "by_purpose": {}}
        if data.get("calls", 0) >= limit:
            raise LLMBudgetExceeded(f"质量分析模型今日调用已达上限（{limit} 次），可调整 QUALITY_LLM_DAILY_CALLS。")
        data["calls"] = data.get("calls", 0) + 1
        data.setdefault("by_purpose", {})[purpose] = data["by_purpose"].get(purpose, 0) + 1
        storage.write_json(path, data)


def status() -> dict[str, Any]:
    cfg = config()
    return {
        "configured": configured(),
        "local": is_local() if cfg["base_url"] else False,
        "provider": cfg.get("provider"),
        "model": cfg.get("model"),
        "daily_limit": int(cfg.get("daily_calls", 0)),
        "used_today": usage_today(),
    }


def parse_json_object(text: str) -> dict[str, Any]:
    cleaned = _FENCE_RE.sub("", (text or "").strip())
    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise LLMError("模型输出不是 JSON 对象") from None
        try:
            data = json.loads(cleaned[start : end + 1])
        except json.JSONDecodeError as exc:
            raise LLMError("模型输出不是合法 JSON") from exc
    if not isinstance(data, dict):
        raise LLMError("模型输出不是 JSON 对象")
    return data


def chat_json(system: str, user: str, *, purpose: str) -> dict[str, Any]:
    """One chat completion returning a JSON object. Raises LLMUnavailable / LLMBudgetExceeded / LLMError."""
    if not configured():
        raise LLMUnavailable("未配置质量分析模型（QUALITY_LLM_BASE_URL / QUALITY_LLM_MODEL / QUALITY_LLM_API_KEY）。")
    cfg = config()
    _reserve(purpose)
    body = {
        "model": cfg["model"],
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "temperature": 0,
        "max_tokens": int(cfg["max_tokens"]),
        "response_format": {"type": "json_object"},
    }
    headers = {"Content-Type": "application/json"}
    if cfg["api_key"]:
        headers["Authorization"] = f"Bearer {cfg['api_key']}"
    request = urllib.request.Request(
        f"{cfg['base_url']}/chat/completions",
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({})) if is_local() else urllib.request.build_opener()
    try:
        with opener.open(request, timeout=float(cfg["timeout_seconds"])) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Provider error bodies (bad key, unknown model, unsupported parameter) explain most failures.
        try:
            detail = exc.read().decode("utf-8", "replace").strip()[:300]
        except OSError:
            detail = ""
        raise LLMError(f"质量分析模型返回 HTTP {exc.code}{'：' + detail if detail else ''}") from exc
    except urllib.error.URLError as exc:
        raise LLMError(f"质量分析模型调用失败：{exc.reason}") from exc
    except (TimeoutError, OSError, json.JSONDecodeError) as exc:
        raise LLMError(f"质量分析模型调用失败：{type(exc).__name__}") from exc
    try:
        choice = payload["choices"][0]
        content = choice["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMError("质量分析模型响应缺少 choices[0].message.content") from exc
    if choice.get("finish_reason") == "length":
        # Reasoning models count reasoning tokens toward max_tokens and may leave content empty.
        details = (payload.get("usage") or {}).get("completion_tokens_details") or {}
        reasoning = f"，其中推理占用 {details['reasoning_tokens']}" if details.get("reasoning_tokens") else ""
        raise LLMError(
            f"质量分析模型输出达到 max_tokens 上限（{cfg['max_tokens']}{reasoning}）被截断，可调大 QUALITY_LLM_MAX_TOKENS。"
        )
    return parse_json_object(content)
