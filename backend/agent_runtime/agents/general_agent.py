"""Default ordinary-chat Agent (`GeneralAgent`) for Main Graph when no Skill is active."""

from __future__ import annotations

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from agent_runtime.context_assembly import ContextAssembler
from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.history import build_history_compaction_capability
from agent_runtime.tools import (
    build_knowledge_toolset,
    build_routing_toolset,
    build_safety_toolset,
)


def create_general_agent(model: Model) -> Agent[HerbLensDeps, str]:
    """Create the default conversational Agent for general chat, TCM Q&A, and Skill guidance."""
    agent: Agent[HerbLensDeps, str] = Agent(
        model=model,
        deps_type=HerbLensDeps,
        output_type=str,
        toolsets=[
            build_routing_toolset(),
            build_knowledge_toolset(),
            build_safety_toolset(include_lifecycle_tools=False),
        ],
        capabilities=[build_history_compaction_capability()],
        retries=2,
    )

    @agent.instructions
    def inject_layered_general_instructions(ctx: RunContext[HerbLensDeps]) -> str:
        assembled = ContextAssembler.assemble(ctx.deps, force_skill=False)
        return assembled.render_for_general_agent(
            pending_skill_offer=ctx.deps.pending_skill_offer
        )

    return agent
