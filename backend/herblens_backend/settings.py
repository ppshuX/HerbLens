"""Minimal Django settings for HerbLens lightweight monolith (MVP)."""

from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

# Development-only fallback key; production must inject HERBLENS_DJANGO_SECRET_KEY.
SECRET_KEY = os.environ.get(
    "HERBLENS_DJANGO_SECRET_KEY",
    "herblens-dev-insecure-local-only-key-change-in-prod",
)
DEBUG = os.environ.get("HERBLENS_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["127.0.0.1", "localhost"]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "accounts.apps.AccountsConfig",
    "knowledge.apps.KnowledgeConfig",
    "agent_runtime.apps.AgentRuntimeConfig",
]

AUTH_USER_MODEL = "accounts.Account"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "herblens_backend.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "herblens_backend.wsgi.application"
ASGI_APPLICATION = "herblens_backend.asgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("HERBLENS_DB_PATH") or BASE_DIR / "db.sqlite3",
        "OPTIONS": {
            "timeout": 20,
        },
    }
}

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"

# Original document binary/text files live under Django MEDIA_ROOT/knowledge/documents/
# and stay outside Git unless explicitly authorized.
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# Shared Knowledge curated Markdown root and embedded Skills root.
KNOWLEDGE_CURATED_DIR = REPO_ROOT / "knowledge" / "curated"
SKILLS_DIR = REPO_ROOT / "skills"

# Local retrieval traces for the Quality workbench (docs/quality-engineering.md). Recording follows
# DEBUG and HERBLENS_RETRIEVAL_TRACE=0 turns it off. Declare HERBLENS_TRACE_DATA_CLASS=synthetic only
# when the environment holds simulated data; query text is recorded only in that case.
RETRIEVAL_TRACE = os.environ.get("HERBLENS_RETRIEVAL_TRACE", "")
RETRIEVAL_TRACE_DIR = Path(os.environ.get("HERBLENS_RETRIEVAL_TRACE_DIR") or BASE_DIR / "var" / "retrieval-traces")
RETRIEVAL_TRACE_RETENTION_DAYS = 30
RETRIEVAL_TRACE_DATA_CLASS = os.environ.get("HERBLENS_TRACE_DATA_CLASS", "real")
# Internal Quality API answers 404 unless DEBUG is on and this token is set.
QUALITY_API_TOKEN = os.environ.get("HERBLENS_QUALITY_API_TOKEN", "")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "filters": {
        "redact_sensitive": {
            "()": "herblens_backend.logging_filters.SensitivePayloadRedactionFilter",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "filters": ["redact_sensitive"],
        },
    },
    "loggers": {
        "django.request": {
            "handlers": ["console"],
            "level": "WARNING",
            "propagate": False,
        },
    },
}
