"""Unified environment-driven LLM model provider configuration for HerbLens."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings


ModelRole = Literal["general", "consultation", "convergence", "report", "observer"]

_EXTRA_BODY_CAPABLE_PROVIDERS = frozenset({"openai_compatible", "deepseek", "ollama"})
_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


class LLMConfigurationError(RuntimeError):
    """Raised when required LLM provider environment variables are missing or invalid."""


def is_local_model_endpoint(base_url: str) -> bool:
    """Return True only when base_url explicitly points to a local loopback interface."""
    raw = (base_url or "").strip()
    if not raw:
        return False
    parsed = urlparse(raw)
    host = (parsed.hostname or "").strip().lower()
    return host in _LOOPBACK_HOSTS


@dataclass(frozen=True)
class LLMConfig:
    """Environment-backed LLM configuration; never prints or logs secret api_key."""

    provider: str = "openai_compatible"
    base_url: str = ""
    api_key: str = field(default="", repr=False)
    model: str = ""
    convergence_model: str = ""
    report_model: str = ""
    observer_model: str = ""
    max_tokens: int = 8192
    timeout_seconds: float = 60.0
    temperature: float = 0.2
    thinking_budget: int | None = None
    extra_body: dict[str, Any] | None = None

    @classmethod
    def from_env(cls, env: dict[str, str] | None = None) -> "LLMConfig":
        source = os.environ if env is None else env

        def _get(key: str, default: str = "") -> str:
            return str(source.get(key, default) or "").strip()

        provider = _get("HERBLENS_LLM_PROVIDER", "openai_compatible").lower()
        base_url = _get("HERBLENS_LLM_BASE_URL")
        api_key = _get("HERBLENS_LLM_API_KEY")
        model = _get("HERBLENS_LLM_MODEL")
        convergence_model = _get("HERBLENS_LLM_CONVERGENCE_MODEL")
        report_model = _get("HERBLENS_LLM_REPORT_MODEL")
        observer_model = _get("HERBLENS_LLM_OBSERVER_MODEL") or _get("HERBLENS_OBSERVER_MODEL")

        max_tokens_raw = _get("HERBLENS_LLM_MAX_TOKENS", "8192")
        timeout_raw = _get("HERBLENS_LLM_TIMEOUT_SECONDS", "60")
        temp_raw = _get("HERBLENS_LLM_TEMPERATURE", "0.2")
        thinking_raw = _get("HERBLENS_LLM_THINKING_BUDGET")
        extra_body_raw = _get("HERBLENS_LLM_EXTRA_BODY_JSON")

        try:
            max_tokens = max(256, int(max_tokens_raw))
            timeout_seconds = max(5.0, float(timeout_raw))
            temperature = float(temp_raw)
        except ValueError as exc:
            raise LLMConfigurationError(f"Invalid numeric LLM setting in environment: {exc}") from exc

        thinking_budget: int | None = None
        if thinking_raw:
            try:
                thinking_budget = int(thinking_raw)
            except ValueError as exc:
                raise LLMConfigurationError("HERBLENS_LLM_THINKING_BUDGET must be an integer.") from exc

        extra_body: dict[str, Any] | None = None
        if extra_body_raw:
            try:
                parsed = json.loads(extra_body_raw)
            except json.JSONDecodeError as exc:
                raise LLMConfigurationError("HERBLENS_LLM_EXTRA_BODY_JSON must be valid JSON.") from exc
            if not isinstance(parsed, dict):
                raise LLMConfigurationError("HERBLENS_LLM_EXTRA_BODY_JSON must decode to a JSON object.")
            extra_body = parsed

        return cls(
            provider=provider,
            base_url=base_url,
            api_key=api_key,
            model=model,
            convergence_model=convergence_model,
            report_model=report_model,
            observer_model=observer_model,
            max_tokens=max_tokens,
            timeout_seconds=timeout_seconds,
            temperature=temperature,
            thinking_budget=thinking_budget,
            extra_body=extra_body,
        )

    @property
    def is_remote_destination(self) -> bool:
        """True unless the model is explicitly served on local loopback (e.g. local Ollama)."""
        if self.provider == "ollama":
            effective_url = self.base_url or "http://127.0.0.1:11434/v1"
            return not is_local_model_endpoint(effective_url)
        if self.provider == "openai_compatible" and is_local_model_endpoint(self.base_url):
            return False
        return True

    def model_name_for(self, role: ModelRole) -> str:
        if role == "convergence" and self.convergence_model:
            return self.convergence_model
        if role == "report" and self.report_model:
            return self.report_model
        if role == "observer" and self.observer_model:
            return self.observer_model
        return self.model

    def build_model_settings(self) -> ModelSettings:
        settings: dict[str, Any] = {
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "timeout": self.timeout_seconds,
        }
        if self.extra_body and self.provider in _EXTRA_BODY_CAPABLE_PROVIDERS:
            settings["extra_body"] = dict(self.extra_body)
        return ModelSettings(**settings)


@dataclass(frozen=True)
class ModelBundle:
    """Resolved Pydantic AI models for Main Graph and Observer Graph roles."""

    consultation_model: Model
    convergence_model: Model
    report_model: Model
    general_model: Model | None = None
    observer_model: Model | None = None
    model_settings: ModelSettings | None = None
    is_remote_model: bool = True

    @property
    def effective_general_model(self) -> Model:
        return self.general_model or self.consultation_model

    @property
    def effective_observer_model(self) -> Model:
        return self.observer_model or self.consultation_model


def build_model_from_config(config: LLMConfig, *, role: ModelRole = "consultation") -> Model:
    """Instantiate a Pydantic AI Model from LLMConfig."""
    model_name = config.model_name_for(role)
    if not model_name:
        raise LLMConfigurationError(
            "Missing HERBLENS_LLM_MODEL configuration. Set HERBLENS_LLM_MODEL before calling a live model."
        )

    if config.provider == "deepseek" or (
        config.provider == "openai_compatible" and "api.deepseek.com" in config.base_url.lower()
    ):
        if not config.api_key:
            raise LLMConfigurationError(
                "Missing HERBLENS_LLM_API_KEY configuration for DeepSeek provider."
            )
        provider_kwargs: dict[str, Any] = {"api_key": config.api_key}
        if config.base_url:
            provider_kwargs["base_url"] = config.base_url
        provider = DeepSeekProvider(**provider_kwargs)
        return OpenAIChatModel(model_name=model_name, provider=provider)

    if config.provider == "openai_compatible":
        if not config.api_key:
            raise LLMConfigurationError(
                "Missing HERBLENS_LLM_API_KEY configuration for openai_compatible provider."
            )
        provider_kwargs = {"api_key": config.api_key}
        if config.base_url:
            provider_kwargs["base_url"] = config.base_url
        provider = OpenAIProvider(**provider_kwargs)
        return OpenAIChatModel(model_name=model_name, provider=provider)

    if config.provider == "ollama":
        base_url = config.base_url or "http://127.0.0.1:11434/v1"
        provider_kwargs = {"base_url": base_url}
        if config.api_key:
            provider_kwargs["api_key"] = config.api_key
        provider = OllamaProvider(**provider_kwargs)
        return OpenAIChatModel(model_name=model_name, provider=provider)

    raise LLMConfigurationError(
        f"Unsupported HERBLENS_LLM_PROVIDER: {config.provider!r}. "
        "Supported values: 'openai_compatible', 'deepseek', 'ollama'."
    )


def build_model_bundle(config: LLMConfig | None = None) -> ModelBundle:
    """Build a complete ModelBundle from environment or explicit LLMConfig."""
    cfg = config or LLMConfig.from_env()
    settings = cfg.build_model_settings()
    primary = build_model_from_config(cfg, role="consultation")
    convergence = (
        primary
        if cfg.model_name_for("convergence") == cfg.model_name_for("consultation")
        else build_model_from_config(cfg, role="convergence")
    )
    report = (
        primary
        if cfg.model_name_for("report") == cfg.model_name_for("consultation")
        else build_model_from_config(cfg, role="report")
    )
    observer = (
        primary
        if cfg.model_name_for("observer") == cfg.model_name_for("consultation")
        else build_model_from_config(cfg, role="observer")
    )
    return ModelBundle(
        consultation_model=primary,
        convergence_model=convergence,
        report_model=report,
        general_model=primary,
        observer_model=observer,
        model_settings=settings,
        is_remote_model=cfg.is_remote_destination,
    )
