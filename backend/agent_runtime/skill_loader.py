"""Embedded Markdown Skill loader and whitelisted progressive reference reader.

Preserves HerbLens's zero-WorkBuddy Skill contract while exposing safe on-demand
reference reading for Pydantic AI toolsets.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from django.conf import settings

from knowledge.services.curated import parse_markdown_text

URL_RE = re.compile(r"https?://[^\s\)\]>]+")


@dataclass(frozen=True)
class SkillKnowledgeRouting:
    """Routing rules declared in a Skill's own references/sources.md."""

    skill_name: str
    sources_path: str
    local_topics: list[str]
    retrieval_policy: str
    external_escalation_enabled: bool
    external_authority_urls: list[str]
    raw_markdown: str
    frontmatter: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LoadedSkill:
    """Loaded embedded Skill metadata, entry body, reference whitelist, and routing contract."""

    name: str
    description: str
    skill_md_path: str
    skill_md_content: str
    available_references: list[str]
    routing: SkillKnowledgeRouting


def _resolve_skill_dir(skill_name: str, *, skills_dir: Path | None = None) -> Path:
    root = Path(skills_dir or settings.SKILLS_DIR).resolve()
    clean_name = (skill_name or "").strip()
    if not clean_name or "/" in clean_name or "\\" in clean_name or clean_name in {".", ".."}:
        raise ValueError(f"Invalid skill_name: {skill_name}")
    skill_dir = (root / clean_name).resolve()
    try:
        skill_dir.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Invalid skill_name: {skill_name}") from exc
    if not skill_dir.is_dir():
        raise FileNotFoundError(f"Skill directory not found: {skill_name}")
    return skill_dir


def list_skill_references(skill_name: str, *, skills_dir: Path | None = None) -> list[str]:
    """Return sorted whitelist of Markdown reference filenames inside skills/<skill>/references/."""
    skill_dir = _resolve_skill_dir(skill_name, skills_dir=skills_dir)
    ref_dir = (skill_dir / "references").resolve()
    if not ref_dir.is_dir():
        return []
    files: list[str] = []
    for candidate in sorted(ref_dir.iterdir()):
        if not candidate.is_file() or candidate.suffix.lower() != ".md":
            continue
        resolved = candidate.resolve()
        try:
            resolved.relative_to(ref_dir)
        except ValueError:
            continue
        files.append(candidate.name)
    return files


def read_skill_reference_file(
    skill_name: str,
    reference_name: str,
    *,
    skills_dir: Path | None = None,
) -> tuple[str, str]:
    """Safely read one whitelisted Markdown file under skills/<skill>/references/.

    Rejects path traversal, absolute paths, non-Markdown files, and files outside the
    Skill's references whitelist.
    """
    skill_dir = _resolve_skill_dir(skill_name, skills_dir=skills_dir)
    ref_dir = (skill_dir / "references").resolve()

    raw = (reference_name or "").strip().split("#", 1)[0].replace("\\", "/")
    if raw.startswith("references/"):
        raw = raw[len("references/") :]
    if not raw or "/" in raw or raw in {".", ".."} or not raw.lower().endswith(".md"):
        raise ValueError(f"Reference file outside whitelist: {reference_name}")

    allowed = set(list_skill_references(skill_name, skills_dir=skills_dir))
    if raw not in allowed:
        raise FileNotFoundError(f"Skill reference not in whitelist for {skill_name}: {raw}")

    target = (ref_dir / raw).resolve()
    try:
        target.relative_to(ref_dir)
    except ValueError as exc:
        raise ValueError(f"Path traversal blocked for reference: {reference_name}") from exc

    return raw, target.read_text(encoding="utf-8")


def load_skill(skill_name: str, *, skills_dir: Path | None = None) -> LoadedSkill:
    """Load an embedded Skill's SKILL.md, reference whitelist, and references/sources.md contract."""
    skill_dir = _resolve_skill_dir(skill_name, skills_dir=skills_dir)
    skill_md = skill_dir / "SKILL.md"
    sources_md = skill_dir / "references" / "sources.md"
    if not skill_md.is_file():
        raise FileNotFoundError(f"Skill entry file not found: {skill_md}")
    if not sources_md.is_file():
        raise FileNotFoundError(f"Skill sources.md not found: {sources_md}")

    skill_raw = skill_md.read_text(encoding="utf-8")
    parsed_skill = parse_markdown_text(skill_raw)
    parsed_sources = parse_markdown_text(sources_md.read_text(encoding="utf-8"))

    fm = parsed_sources.frontmatter
    local_topics = [str(t) for t in fm.get("local_knowledge_topics", []) if str(t).strip()]
    retrieval_policy = str(fm.get("retrieval_policy", "local_first"))
    external_enabled = bool(fm.get("external_escalation_enabled", True))
    urls = sorted(set(URL_RE.findall(parsed_sources.body)))

    repo_root = Path(settings.REPO_ROOT).resolve()
    try:
        sources_rel = str(sources_md.relative_to(repo_root)).replace("\\", "/")
    except ValueError:
        sources_rel = str(sources_md).replace("\\", "/")
    try:
        skill_rel = str(skill_md.relative_to(repo_root)).replace("\\", "/")
    except ValueError:
        skill_rel = str(skill_md).replace("\\", "/")

    routing = SkillKnowledgeRouting(
        skill_name=str(parsed_skill.frontmatter.get("name", skill_name)),
        sources_path=sources_rel,
        local_topics=local_topics,
        retrieval_policy=retrieval_policy,
        external_escalation_enabled=external_enabled,
        external_authority_urls=urls,
        raw_markdown=parsed_sources.raw_text,
        frontmatter=fm,
    )

    return LoadedSkill(
        name=str(parsed_skill.frontmatter.get("name", skill_name)),
        description=str(parsed_skill.frontmatter.get("description", "")),
        skill_md_path=skill_rel,
        skill_md_content=skill_raw,
        available_references=list_skill_references(skill_name, skills_dir=skills_dir),
        routing=routing,
    )
