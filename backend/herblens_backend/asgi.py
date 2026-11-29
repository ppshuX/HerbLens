"""ASGI entry point for HerbLens backend (required for async SSE streaming views)."""

import os
from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "herblens_backend.settings")
application = get_asgi_application()
