"""Which agent runs each stage. Stub mode uses stubs everywhere; otherwise real agents run the
stages built so far (M2: Clarifying and Briefing; M4: Researching, which also runs in stub mode
against the mock web) and stubs fill the rest until their milestone."""

from __future__ import annotations

from forge.agents.base import Agent
from forge.agents.intake import IntakeAgent
from forge.agents.merge import MergeAgent
from forge.agents.stubs import StubAgent
from forge.core.config import LLMMode, Settings
from forge.pipeline.states import RunState
from forge.research.stage import ResearchAgent

REAL_AGENTS: dict[RunState, type[Agent]] = {
    RunState.CLARIFYING: IntakeAgent,
    RunState.BRIEFING: MergeAgent,
    RunState.RESEARCHING: ResearchAgent,
}
#: Stages whose real agent also runs in stub mode, against stub inputs (M4: the mock web).
STUB_CAPABLE = frozenset({RunState.RESEARCHING})


def get_agent(stage: RunState, settings: Settings) -> Agent:
    if stage in STUB_CAPABLE:
        return REAL_AGENTS[stage]()
    if settings.llm_mode is not LLMMode.STUB and stage in REAL_AGENTS:
        return REAL_AGENTS[stage]()
    return StubAgent(stage)
