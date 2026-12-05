"""Helpers for M4 research tests: a run sitting in Researching with a confirmed brief, the
research context, and a fake gateway that plays a model (no network)."""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.agents.base import AgentContext
from forge.core.config import Settings
from forge.gateway.client import LLMResult
from forge.gateway.pricing import TokenUsage
from forge.gateway.providers.base import Document
from forge.models import Project, Run, User
from forge.pipeline.states import RunState
from tests.unit.test_contracts import BRIEF

F = async_sessionmaker[AsyncSession]


def brief(size: str, title: str = "Hostel bill split") -> dict[str, Any]:
    b = dict(BRIEF)
    b.update(
        {
            "title": title,
            "size": size,
            "size_reason": "test",
            "schema_version": "1.0",
        }
    )
    return b


async def research_run(
    f: F,
    *,
    cap: str = "5",
    fetch_budget: int = 150,
    email: str | None = None,
    shares: dict[str, float] | None = None,
) -> Run:
    async with f() as s, s.begin():
        user = User(
            email=email or f"r{uuid.uuid4().hex[:8]}@example.com",
            display_name="R",
            password_hash="x",
        )
        s.add(user)
        await s.flush()
        project = Project(owner_id=user.id, title="Hostel bill split", idea_text="idea")
        s.add(project)
        await s.flush()
        run = Run(
            project_id=project.id,
            state="Researching",
            cost_cap_usd=Decimal(cap),
            fetch_budget=fetch_budget,
            research_budget_shares=shares,
        )
        s.add(run)
    return run


def context(settings: Settings, f: F, run: Run, size: str, *, gateway: Any = None) -> AgentContext:
    return AgentContext(
        run_id=run.id,
        stage=RunState.RESEARCHING,
        project_title="Hostel bill split",
        idea_text="idea",
        settings=settings,
        previous={"idea_brief": brief(size)},
        gateway=gateway,
        db=f,
    )


@dataclass
class FakeGateway:
    """Answers research calls with ``responder(agent, documents, messages) -> model instance``.

    Records every request, the highest number of calls in flight, and reports cache reads on
    every call after the first (like a provider with prompt caching)."""

    responder: Callable[[str, list[Document], list[dict[str, Any]]], BaseModel]
    delay_s: float = 0.0
    cost: Decimal = Decimal("0.01")
    requests: list[dict[str, Any]] = field(default_factory=list)
    in_flight: int = 0
    max_in_flight: int = 0

    async def call(
        self,
        agent: str,
        messages: list[dict[str, Any]],
        *,
        run_id: uuid.UUID | None = None,
        documents: list[Document] | None = None,
        output_schema: type[BaseModel] | None = None,
        **_: Any,
    ) -> LLMResult:
        self.in_flight += 1
        self.max_in_flight = max(self.max_in_flight, self.in_flight)
        try:
            docs = list(documents or [])
            self.requests.append({"agent": agent, "messages": messages, "documents": docs})
            if self.delay_s:
                await asyncio.sleep(self.delay_s)
            parsed = self.responder(agent, docs, messages)
            first = len(self.requests) == 1
            return LLMResult(
                text=parsed.model_dump_json(),
                parsed=parsed,
                stop_reason="end",
                usage=TokenUsage(1000, 200, 0 if first else 800, 800 if first else 0),
                cost_usd=self.cost,
                latency_ms=1,
                call_id=uuid.uuid4(),
                mode="live",
            )
        finally:
            self.in_flight -= 1
