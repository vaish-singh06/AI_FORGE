"""The interface every stage agent implements (stubs in M1, real agents from M2)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from typing import Any, Protocol

from forge.core.config import Settings
from forge.pipeline.states import RunState


@dataclass(frozen=True)
class InputDoc:
    """One of the user's inputs, already cut to its share of the token budget (M2)."""

    id: str
    kind: str  # text | link | file
    name: str
    text: str


@dataclass(frozen=True)
class AgentContext:
    run_id: uuid.UUID
    stage: RunState
    project_title: str
    idea_text: str
    settings: Settings
    #: Latest content of earlier artifacts, by kind.
    previous: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: The LLM gateway (P5); None for agents that make no model calls.
    gateway: Any = None
    #: The user's idea inputs in budget order (M2). Never empty: falls back to the idea text.
    inputs: tuple[InputDoc, ...] = ()
    #: The size the user chose (D10). With it, Clarifying keeps the draft and re-asks only.
    size_override: str | None = None
    #: Session factory for agents that read and write their own tables (M4 research).
    db: Any = None


class Agent(Protocol):
    name: str

    async def run(self, ctx: AgentContext) -> dict[str, Any]:
        """Return artifact content that validates against the stage's contract."""
        ...


class AgentError(RuntimeError):
    """An agent failed in a way worth retrying."""


class AgentOutputError(AgentError):
    """The model's output still broke the rules after one repair call (M2, D8)."""
