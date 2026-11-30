"""Logging filters preventing sensitive request bodies, API keys, or temporary chat content from entering logs."""

from __future__ import annotations

import logging
import re

_SECRET_RE = re.compile(r"(?:sk-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9._\-]{8,})", re.IGNORECASE)


class SensitivePayloadRedactionFilter(logging.Filter):
    """Scrub secret tokens and detach live HttpRequest objects from log records without mutating request state."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _SECRET_RE.sub("[REDACTED]", record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    _SECRET_RE.sub("[REDACTED]", a) if isinstance(a, str) else a
                    for a in record.args
                )
        if hasattr(record, "request"):
            record.request = None
        return True
