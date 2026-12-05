"""Cost control for the research stage (D13, D15).

* :class:`CallLimiter`: at most four model calls at once per run (AC-M4.9), and a record of the
  highest number seen so tests can prove it;
* :func:`split_budgets`: each scout's share of the run's remaining cap and fetch budget;
* :class:`ScoutBudget`: checked before every model call and every fetch batch. A scout that runs
  out stops with ``budget_reached`` and keeps its claims; the run cap is still enforced by the
  gateway (ADR-001), whatever the scout's share says.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_DOWN, Decimal
from typing import TypeVar

MAX_CONCURRENT_CALLS = 4
#: D15 default shares by mission. A scout covering two missions gets the sum.
DEFAULT_SHARES: dict[str, float] = {
    "A": 0.25,
    "B": 0.15,
    "C": 0.20,
    "D": 0.15,
    "E": 0.15,
    "F": 0.10,
}
#: Part of the remaining cap kept back for deduplication and contradiction calls.
RESERVE = Decimal("0.10")
#: D15: largest document text sent in one extraction call (≈ 40k tokens at 3 chars per token).
MAX_EXTRACT_CHARS = 120_000
_USD = Decimal("0.000001")

T = TypeVar("T")


class ScoutBudgetReached(Exception):  # noqa: N818 - a stop signal, not an error
    """This scout spent its share. Its claims are kept; other scouts carry on."""


class CallLimiter:
    """A semaphore that also remembers the highest number of calls in flight."""

    def __init__(self, limit: int = MAX_CONCURRENT_CALLS) -> None:
        self.limit = limit
        self._sem = asyncio.Semaphore(limit)
        self.in_flight = 0
        self.max_seen = 0
        self.calls = 0

    async def run(self, make: Callable[[], Awaitable[T]]) -> T:
        async with self._sem:
            self.in_flight += 1
            self.calls += 1
            self.max_seen = max(self.max_seen, self.in_flight)
            try:
                return await make()
            finally:
                self.in_flight -= 1


@dataclass(frozen=True)
class Share:
    usd: Decimal
    pages: int


def shares_for(missions: Sequence[str], overrides: Mapping[str, float] | None) -> float:
    table = {**DEFAULT_SHARES, **{k: float(v) for k, v in (overrides or {}).items()}}
    return sum(max(0.0, table.get(m, 0.0)) for m in missions)


def split_budgets(
    scouts: Sequence[tuple[str, Sequence[str]]],
    *,
    remaining_usd: Decimal,
    remaining_pages: int,
    overrides: Mapping[str, float] | None = None,
) -> dict[str, Share]:
    """Split what is left of the run between scouts by their missions' shares (D15).

    Shares are normalised over the scouts that run, so a size S run (A, C, D) uses the whole
    budget. Two scouts on one mission (size L halves) split that mission's share. A user
    override can make one mission's share tiny (TC-M4.6); the others keep theirs.
    """
    per_mission: dict[str, int] = {}
    for _, missions in scouts:
        for m in missions:
            per_mission[m] = per_mission.get(m, 0) + 1
    weights = {
        sid: sum(shares_for([m], overrides) / per_mission[m] for m in missions)
        for sid, missions in scouts
    }
    defaults = {
        sid: sum(DEFAULT_SHARES[m] / per_mission[m] for m in missions) for sid, missions in scouts
    }
    total = sum(defaults.values()) or 1.0  # normalise by the defaults: overrides shrink a share
    usd_pool = max(Decimal(0), remaining_usd) * (1 - RESERVE)
    out: dict[str, Share] = {}
    for sid, _ in scouts:
        frac = Decimal(str(weights[sid] / total))
        usd = (usd_pool * frac).quantize(_USD, rounding=ROUND_DOWN)
        pages = int(remaining_pages * weights[sid] / total)
        out[sid] = Share(usd, max(pages, 0))
    return out


@dataclass
class ScoutBudget:
    """Spend of one scout against its share. ``charged`` is False in stub/replay (no cost)."""

    usd: Decimal
    pages: int
    spent_usd: Decimal = Decimal(0)
    pages_used: int = 0
    last_call_usd: Decimal = Decimal(0)
    charged: bool = True

    def check_call(self) -> None:
        """Before a model call: stop if the next call (estimated as the last one) won't fit."""
        if self.charged and (self.usd <= 0 or self.spent_usd + self.last_call_usd > self.usd):
            raise ScoutBudgetReached(f"spent US${self.spent_usd} of US${self.usd}")

    def check_pages(self) -> int:
        """Before fetching: how many pages may still be read. None left → stop."""
        left = self.pages_left()
        if left <= 0:
            raise ScoutBudgetReached(f"read {self.pages_used} of {self.pages} pages")
        return left

    def add_call(self, cost: Decimal) -> None:
        self.spent_usd += cost
        self.last_call_usd = max(self.last_call_usd, cost)

    def pages_left(self) -> int:
        return max(0, self.pages - self.pages_used)
