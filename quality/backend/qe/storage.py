"""JSON file storage for Quality.

Local data (findings, drafts, runs, usage counters) lives under QUALITY_LOCAL_DIR, which is ignored
by Git because it may contain real health information. The reviewed synthetic dataset lives under
QUALITY_DATASET_DIR and is tracked in Git.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from django.conf import settings
from django.utils import timezone

SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
_SHARING_RETRIES = 6


class NotFound(LookupError):
    """Raised when a stored object does not exist."""


def now_iso() -> str:
    return timezone.localtime().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    return f"{prefix}-{timezone.localtime():%Y%m%d-%H%M%S}-{secrets.token_hex(2)}"


def check_id(value: str) -> str:
    if not isinstance(value, str) or not SAFE_ID_RE.match(value):
        raise ValueError(f"非法标识：{value!r}")
    return value


def local_dir(name: str) -> Path:
    path = Path(settings.QUALITY_LOCAL_DIR) / name
    path.mkdir(parents=True, exist_ok=True)
    return path


def _retry_on_sharing_violation(action: Callable[[], Any]) -> Any:
    """On Windows a file being read cannot be replaced (and vice versa) for a brief moment."""
    for attempt in range(_SHARING_RETRIES):
        try:
            return action()
        except PermissionError:
            if attempt == _SHARING_RETRIES - 1:
                raise
            time.sleep(0.05 * (attempt + 1))
    return None


def read_json(path: Path) -> Any:
    return json.loads(_retry_on_sharing_violation(lambda: path.read_text(encoding="utf-8")))


def write_json(path: Path, data: Any) -> None:
    """Write atomically so a crash never leaves a half-written record."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        _retry_on_sharing_violation(lambda: os.replace(tmp, path))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load_object(kind: str, object_id: str) -> dict[str, Any]:
    path = local_dir(kind) / f"{check_id(object_id)}.json"
    if not path.is_file():
        raise NotFound(f"{kind}/{object_id}")
    return read_json(path)


def save_object(kind: str, object_id: str, data: dict[str, Any]) -> None:
    write_json(local_dir(kind) / f"{check_id(object_id)}.json", data)


def delete_object(kind: str, object_id: str) -> None:
    (local_dir(kind) / f"{check_id(object_id)}.json").unlink(missing_ok=True)


def list_objects(kind: str) -> list[dict[str, Any]]:
    items = []
    for path in sorted(local_dir(kind).glob("*.json"), reverse=True):
        try:
            items.append(read_json(path))
        except (OSError, json.JSONDecodeError):
            continue
    return items
