"""Model calls made by research: limited to four at once, charged to a scout's budget, checked
in code with one repair call (same pattern as M2, ``agents/llm.py``)."""

from __future__ import annotations

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from forge.agents.base import AgentOutputError
from forge.gateway.errors import LLMSchemaError
from forge.gateway.providers.base import Document
from forge.intake.validate import leak_errors
from forge.research.budget import CallLimiter, ScoutBudget

Check = Callable[[Any], list[str]]


@dataclass
class CallStats:
    calls: int = 0
    cost_usd: Decimal = Decimal(0)
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    call_ids: list[uuid.UUID] = field(default_factory=list)

    def add(self, other: CallStats) -> None:
        self.calls += other.calls
        self.cost_usd += other.cost_usd
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.call_ids += other.call_ids

    @property
    def cache_hit_rate(self) -> float | None:
        """Share of input tokens read from the cache; ``None`` when nothing was sent."""
        total = self.input_tokens + self.cache_read_tokens + self.cache_write_tokens
        return None if total == 0 else self.cache_read_tokens / total


def _repair(errors: Sequence[str]) -> str:
    listed = "\n".join(f"- {e}" for e in errors[:12])
    return (
        f"Your previous answer broke these rules:\n{listed}\n"
        "Return the corrected JSON object only, following every rule."
    )


class ResearchLLM:
    def __init__(self, gateway: Any, run_id: uuid.UUID, limiter: CallLimiter) -> None:
        self.gateway = gateway
        self.run_id = run_id
        self.limiter = limiter
        self.stats = CallStats()

    async def call[M: BaseModel](
        self,
        agent: str,
        schema: type[M],
        instruction: str,
        documents: Sequence[Document],
        *,
        check: Check | None = None,
        budget: ScoutBudget | None = None,
    ) -> tuple[M, CallStats]:
        """``instruction`` is FORGE's own text; untrusted text goes in ``documents`` only."""
        stats = CallStats()
        messages: list[dict[str, Any]] = [{"role": "user", "content": instruction}]
        errors: list[str] = []
        for attempt in range(2):
            if budget is not None:
                budget.check_call()
            try:
                sent = list(messages)
                result = await self.limiter.run(
                    lambda sent=sent: self.gateway.call(  # type: ignore[misc]
                        agent,
                        sent,
                        run_id=self.run_id,
                        documents=list(documents),
                        output_schema=schema,
                    )
                )
            except LLMSchemaError as exc:
                text, errors = exc.text, list(exc.details) or [str(exc)]
                stats.calls += 1
            else:
                stats.calls += 1
                stats.cost_usd += result.cost_usd
                stats.input_tokens += result.usage.input_tokens
                stats.output_tokens += result.usage.output_tokens
                stats.cache_read_tokens += result.usage.cache_read_tokens
                stats.cache_write_tokens += result.usage.cache_write_tokens
                stats.call_ids.append(result.call_id)
                if budget is not None:
                    budget.add_call(result.cost_usd)
                text = result.text
                parsed = result.parsed
                if not isinstance(parsed, schema):  # pragma: no cover - the gateway parsed it
                    raise AgentOutputError(f"{agent}: the gateway returned no parsed output")
                errors = leak_errors(text) + (check(parsed) if check else [])
                if not errors:
                    self.stats.add(stats)
                    return parsed, stats
            if attempt == 0:
                messages = [
                    *messages,
                    {"role": "assistant", "content": text or "(no output)"},
                    {"role": "user", "content": _repair(errors)},
                ]
        self.stats.add(stats)
        raise AgentOutputError(
            f"{agent}: the model's answer still broke the rules after one repair: "
            + "; ".join(errors[:5])
        )
