"""Settings for the standalone Quality workbench backend.

Quality has no database: reviewed datasets live in Git as JSON, while local data (findings, drafts,
runs, usage counters) lives in a Git-ignored directory. It talks to HerbLens only through the local
internal HTTP API and reads HerbLens retrieval traces as files; it never imports HerbLens code.
"""

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
QUALITY_ROOT = BACKEND_DIR.parent
REPO_ROOT = QUALITY_ROOT.parent


def _load_dotenv(path: Path) -> None:
    """Fill unset variables from quality/.env (Git-ignored) so Quality starts on its own."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


if os.environ.get("QUALITY_SKIP_DOTENV") != "1":
    _load_dotenv(QUALITY_ROOT / ".env")


def _env_path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name) or default).resolve()


SECRET_KEY = os.environ.get("QUALITY_DJANGO_SECRET_KEY", "quality-dev-insecure-local-only-key")
DEBUG = os.environ.get("QUALITY_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = ["qe.apps.QeConfig"]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]
ROOT_URLCONF = "quality_backend.urls"
WSGI_APPLICATION = "quality_backend.wsgi.application"
DATABASES: dict = {}

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = False
USE_TZ = True

# HerbLens internal API and trace exchange directory.
QUALITY_HERBLENS_URL = os.environ.get("QUALITY_HERBLENS_URL", "http://127.0.0.1:8000").rstrip("/")
QUALITY_HERBLENS_TOKEN = os.environ.get("QUALITY_HERBLENS_TOKEN", "")
QUALITY_HERBLENS_TIMEOUT_SECONDS = float(os.environ.get("QUALITY_HERBLENS_TIMEOUT_SECONDS", "20"))
QUALITY_TRACE_DIR = _env_path("QUALITY_TRACE_DIR", REPO_ROOT / "backend" / "var" / "retrieval-traces")

# Quality storage: Git-ignored local data and the reviewed synthetic dataset tracked in Git.
QUALITY_LOCAL_DIR = _env_path("QUALITY_LOCAL_DIR", QUALITY_ROOT / "local")
QUALITY_DATASET_DIR = _env_path("QUALITY_DATASET_DIR", QUALITY_ROOT / "datasets" / "stage3-evidence")
# Evaluation runs execute in a background thread; tests run them inline.
QUALITY_RUN_SYNC = os.environ.get("QUALITY_RUN_SYNC") == "1"

# Quality analysis model, configured independently from the HerbLens product model.
QUALITY_LLM = {
    "provider": os.environ.get("QUALITY_LLM_PROVIDER", "openai_compatible").strip().lower(),
    "base_url": os.environ.get("QUALITY_LLM_BASE_URL", "").strip(),
    "api_key": os.environ.get("QUALITY_LLM_API_KEY", "").strip(),
    "model": os.environ.get("QUALITY_LLM_MODEL", "").strip(),
    # Reasoning models (e.g. deepseek-flash) count reasoning tokens toward this limit.
    "max_tokens": int(os.environ.get("QUALITY_LLM_MAX_TOKENS", "16384")),
    "timeout_seconds": float(os.environ.get("QUALITY_LLM_TIMEOUT_SECONDS", "90")),
    "daily_calls": int(os.environ.get("QUALITY_LLM_DAILY_CALLS", "60")),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"qe": {"handlers": ["console"], "level": "INFO"}},
}
