"""Type-safe runtime dependency injection container for Pydantic AI Agents."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_runtime.knowledge_retrieval import KnowledgeRetrievalService


class ConsultationStage:
    """Explicit 4-stage + terminal consultation lifecycle states."""

    OPENING = "opening"
    DYNAMIC_INQUIRY = "dynamic_inquiry"
    CONVERGENCE = "convergence"
    REPORT_GENERATED = "report_generated"
    STOPPED_BY_USER = "stopped_by_user"
    EMERGENCY_INTERRUPTED = "emergency_interrupted"


@dataclass
class HerbLensDeps:
    """Request-scoped isolated dependencies injected via Pydantic AI RunContext."""

    session_id: str
    skill_name: str
    skills_dir: Path
    retrieval_service: KnowledgeRetrievalService
    stage: str = ConsultationStage.OPENING
    loaded_references: list[str] = field(default_factory=list)
    citations_collected: list[str] = field(default_factory=list)
    evidence_records: list[dict[str, Any]] = field(default_factory=list)
    tool_audit_log: list[dict[str, Any]] = field(default_factory=list)
    emergency_triggered: bool = False
    emergency_reason: str = ""
    user_stopped: bool = False
    user_stop_reason: str = ""
    concluding_this_turn: bool = False
    ready_for_convergence: bool = False
    ready_for_convergence_reason: str = ""

    def record_citation(self, label: str) -> None:
        clean = label.strip()
        if clean and clean not in self.citations_collected:
            self.citations_collected.append(clean)

    def record_loaded_reference(self, filename: str) -> None:
        clean = filename.strip()
        if clean and clean not in self.loaded_references:
            self.loaded_references.append(clean)
