"""Minimal embedded Skill loader for HerbLens Agent Runtime (zero WorkBuddy dependency)."""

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
    """Loaded embedded Skill metadata and its dedicated sources.md routing contract."""

    name: str
    description: str
    skill_md_path: str
    routing: SkillKnowledgeRouting


def load_skill(skill_name: str, *, skills_dir: Path | None = None) -> LoadedSkill:
    """Load an embedded Skill's SKILL.md and dedicated references/sources.md from disk."""
    root = Path(skills_dir or settings.SKILLS_DIR).resolve()
    skill_dir = (root / skill_name).resolve()
    try:
        skill_dir.relative_to(root)
    except ValueError as exc:
        raise ValueError(f"Invalid skill_name: {skill_name}") from exc

    skill_md = skill_dir / "SKILL.md"
    sources_md = skill_dir / "references" / "sources.md"
    if not skill_md.is_file():
        raise FileNotFoundError(f"Skill entry file not found: {skill_md}")
    if not sources_md.is_file():
        raise FileNotFoundError(f"Skill sources.md not found: {sources_md}")

    parsed_skill = parse_markdown_text(skill_md.read_text(encoding="utf-8"))
    parsed_sources = parse_markdown_text(sources_md.read_text(encoding="utf-8"))

    fm = parsed_sources.frontmatter
    local_topics = [str(t) for t in fm.get("local_knowledge_topics", []) if str(t).strip()]
    retrieval_policy = str(fm.get("retrieval_policy", "local_first"))
    external_enabled = bool(fm.get("external_escalation_enabled", True))
    urls = sorted(set(URL_RE.findall(parsed_sources.body)))

    routing = SkillKnowledgeRouting(
        skill_name=str(parsed_skill.frontmatter.get("name", skill_name)),
        sources_path=str(sources_md.relative_to(Path(settings.REPO_ROOT).resolve())).replace("\\", "/"),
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
        skill_md_path=str(skill_md.relative_to(Path(settings.REPO_ROOT).resolve())).replace("\\", "/"),
        routing=routing,
    )
