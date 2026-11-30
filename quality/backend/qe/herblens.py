"""HTTP client for the HerbLens local internal API (the only way Quality reaches HerbLens code)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from django.conf import settings


class HerbLensUnavailable(RuntimeError):
    """HerbLens is not running, the internal API is disabled, or the token does not match."""


class HerbLensError(RuntimeError):
    """HerbLens answered with an unexpected error status."""

    def __init__(self, status: int, payload: Any) -> None:
        super().__init__(f"HerbLens 返回 HTTP {status}")
        self.status = status
        self.payload = payload


class HerbLensClient:
    def __init__(self, base_url: str | None = None, token: str | None = None, timeout: float | None = None) -> None:
        self.base_url = (base_url or settings.QUALITY_HERBLENS_URL).rstrip("/")
        self.token = settings.QUALITY_HERBLENS_TOKEN if token is None else token
        self.timeout = timeout or settings.QUALITY_HERBLENS_TIMEOUT_SECONDS
        # Local loopback traffic must not go through any system proxy.
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.token:
            raise HerbLensUnavailable("未配置 QUALITY_HERBLENS_TOKEN，无法调用 HerbLens 内部接口。")
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        request = urllib.request.Request(
            f"{self.base_url}{path}",
            data=data,
            method=method,
            headers={"X-HerbLens-Quality-Token": self.token, "Content-Type": "application/json"},
        )
        try:
            with self._opener.open(request, timeout=self.timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            try:
                payload = json.loads(exc.read().decode("utf-8"))
            except (ValueError, OSError):
                payload = None
            if not isinstance(payload, dict):
                payload = None
            if exc.code == 404 and payload is not None and payload.get("error") == "not_found":
                raise HerbLensUnavailable(
                    "HerbLens 内部接口未启用或令牌不匹配（需 HERBLENS_DEBUG=1 且两侧令牌一致）。"
                ) from exc
            if exc.code == 404 and payload is None:
                # A plain Django 404 page: the server on this port has no Quality routes at all.
                raise HerbLensUnavailable(
                    f"{self.base_url} 上的服务没有 Quality 内部接口，可能运行的是不含检索记录改动的 HerbLens 版本。"
                ) from exc
            raise HerbLensError(exc.code, payload or {}) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise HerbLensUnavailable(f"无法连接 HerbLens（{self.base_url}）：{exc}") from exc

    def meta(self) -> dict[str, Any]:
        return self._request("GET", "/api/internal/quality/meta/")

    def search(
        self,
        query: str,
        *,
        topics: list[str] | None = None,
        limit: int = 3,
        include_content: bool = False,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/internal/quality/retrieval/search/",
            {"query": query, "topics": topics, "limit": limit, "include_content": include_content},
        )

    def knowledge(self, knowledge_id: str, *, include_unverified: bool = False) -> dict[str, Any] | None:
        path = f"/api/internal/quality/knowledge/{urllib.parse.quote(knowledge_id)}/"
        if include_unverified:
            path += "?include_unverified=1"
        try:
            return self._request("GET", path)
        except HerbLensError as exc:
            if exc.status == 404:
                return None
            raise


def get_client() -> HerbLensClient:
    """Factory used by views; tests replace it with a fake client."""
    return HerbLensClient()
