"""Stage 1 (Opening) & Stage 2 (Dynamic Inquiry) streaming consultation Agent."""

from __future__ import annotations

from pydantic_ai import Agent, RunContext
from pydantic_ai.models import Model

from agent_runtime.context_assembly import ContextAssembler
from agent_runtime.dependencies import HerbLensDeps
from agent_runtime.history import build_history_compaction_capability
from agent_runtime.tools import (
    build_knowledge_toolset,
    build_safety_toolset,
    build_skill_toolset,
)


def create_consultation_agent(model: Model) -> Agent[HerbLensDeps, str]:
    """Build the multi-turn dialogue Agent executing embedded Markdown Skills via ContextAssembler."""
    agent: Agent[HerbLensDeps, str] = Agent(
        model=model,
        deps_type=HerbLensDeps,
        output_type=str,
        toolsets=[
            build_skill_toolset(),
            build_knowledge_toolset(),
            build_safety_toolset(),
        ],
        capabilities=[build_history_compaction_capability()],
        retries=2,
    )

    @agent.instructions
    def inject_layered_skill_instructions(ctx: RunContext[HerbLensDeps]) -> str:
        assembled = ContextAssembler.assemble(ctx.deps, force_skill=True)
        return assembled.render_for_skill_agent()

    return agent
