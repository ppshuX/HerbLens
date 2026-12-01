"""Type-safe runtime dependency injection container for Pydantic AI Agents."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agent_runtime.knowledge_retrieval import KnowledgeRetrievalService


class ConsultationStage:
    """Lifecycle states for ordinary chat (`idle`) and per-consultation 4-stage execution."""

    IDLE = "idle"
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
    skills_dir: Path
    retrieval_service: KnowledgeRetrievalService
    active_skill: str = ""
    pending_skill_offer: str = ""
    offered_skill_this_turn: str = ""
    stage: str = ConsultationStage.IDLE

    # Layered Context Assembly inputs (read-only inside Main Graph)
    user_instructions: str = ""
    active_context_items: list[dict[str, str]] = field(default_factory=list)
    # L5 slots reserved for PR #4B (kept empty in PR #4A)
    ordinary_memory_items: list[str] = field(default_factory=list)
    authorized_consultation_summaries: list[str] = field(default_factory=list)

    loaded_references: list[str] = field(default_factory=list)
    loaded_references_this_turn: set[str] = field(default_factory=set)
    compacted_references: set[str] = field(default_factory=set)
    citations_collected: list[str] = field(default_factory=list)
    evidence_records: list[dict[str, Any]] = field(default_factory=list)
    tool_audit_log: list[dict[str, Any]] = field(default_factory=list)

    # Retrieval trace context for the Quality workbench; an empty trace_id records nothing.
    trace_id: str = ""
    trace_phase: str = ""
    consultation_seq: int = 0

    # Safe default: never transmit `authorized_local` document fulltext to remote LLM providers.
    allow_authorized_local_fulltext: bool = False
    on_local_fulltext_read: Callable[[], None] | None = field(default=None, repr=False)
    # Callback wired by runtime service so emergency tool persists immediately inside tool call.
    on_emergency_persist: Callable[[str], Awaitable[None]] | None = field(default=None, repr=False)

    # Scoped strictly to the current active consultation turn/sequence (never bricks whole session).
    emergency_triggered: bool = False
    emergency_reason: str = ""
    user_stopped: bool = False
    user_stop_reason: str = ""
    report_declined: bool = False
    concluding_this_turn: bool = False
    ready_for_convergence: bool = False
    ready_for_convergence_reason: str = ""

    @property
    def skill_name(self) -> str:
        """Active Skill identifier for Skill toolsets (defaults to inquire-tree when invoked)."""
        return self.active_skill or "inquire-tree"

    def record_citation(self, label: str) -> None:
        clean = label.strip()
        if clean and clean not in self.citations_collected:
            self.citations_collected.append(clean)

    def record_loaded_reference(self, filename: str) -> None:
        clean = filename.strip()
        if clean and clean not in self.loaded_references:
            self.loaded_references.append(clean)
        if clean:
            self.loaded_references_this_turn.add(clean)
            self.compacted_references.discard(clean)
