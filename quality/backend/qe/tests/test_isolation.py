"""Architecture boundary: Quality never imports HerbLens code, and HerbLens never depends on Quality."""

import ast
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

HERBLENS_PACKAGES = {"agent_runtime", "knowledge", "accounts", "herblens_backend"}
QUALITY_PACKAGES = {"qe", "quality_backend"}


def imported_roots(root: Path) -> dict[str, set[str]]:
    found: dict[str, set[str]] = {}
    for path in root.rglob("*.py"):
        if any(part in {".venv", "node_modules", "__pycache__"} for part in path.parts):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names = [node.module]
            else:
                continue
            for name in names:
                found.setdefault(name.split(".")[0], set()).add(str(path.relative_to(root)))
    return found


class IsolationTests(SimpleTestCase):
    def test_quality_does_not_import_herblens(self) -> None:
        roots = imported_roots(Path(settings.BACKEND_DIR))
        leaked = {pkg: sorted(files) for pkg, files in roots.items() if pkg in HERBLENS_PACKAGES}
        self.assertEqual(leaked, {})

    def test_herblens_does_not_import_quality(self) -> None:
        herblens_backend = Path(settings.REPO_ROOT) / "backend"
        roots = imported_roots(herblens_backend)
        leaked = {pkg: sorted(files) for pkg, files in roots.items() if pkg in QUALITY_PACKAGES}
        self.assertEqual(leaked, {})
