"""WSGI entry for the Quality workbench backend."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "quality_backend.settings")
application = get_wsgi_application()
