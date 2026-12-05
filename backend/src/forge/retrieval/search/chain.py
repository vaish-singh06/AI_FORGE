"""Try search providers in order; fall back on error, timeout or no results (AC-M3.1, TC-M3.2).

Each provider gets one call plus up to ``retries`` retries on rate limiting, server errors,
timeouts and network failures (with backoff). A rejected key or an empty answer moves straight to
the next provider. Every attempt is reported (for the ``search_calls`` ledger) and logged with
provider, latency and result count: never the query.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal

import httpx

from forge.contracts.retrieval import SearchResult
from forge.core.logging import get_logger
from forge.retrieval.search.base import (
    MAX_RESULTS,
    SearchAdapter,
    SearchAuthError,
    SearchConnection,
    SearchError,
)

log = get_logger("forge.search")
RETRYABLE = frozenset({"rate_limited", "server_error", "timeout", "network"})
Sleep = Callable[[float], Awaitable[None]]
BeforeCall = Callable[[str, Decimal], Awaitable[None]]


@dataclass(frozen=True)
class Link:
    conn: SearchConnection
    adapter: SearchAdapter
    price: Decimal


@dataclass(frozen=True)
class Attempt:
    provider: str
    ok: bool
    result_count: int
    latency_ms: int
    cost: Decimal
    #: Why the chain moved on from this provider (None when it answered with results).
    fallback_reason: str | None


@dataclass
class SearchOutcome:
    results: list[SearchResult]
    provider: str | None
    attempts: list[Attempt] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


class SearchUnavailableError(Exception):
    """Every provider failed. ``attempts`` says why, for the ledger and the user."""

    def __init__(self, attempts: list[Attempt], warnings: list[str]) -> None:
        super().__init__("No search provider could answer: " + "; ".join(warnings))
        self.attempts = attempts
        self.warnings = warnings


class NoSearchProviderError(Exception):
    pass


async def _one(
    link: Link,
    query: str,
    n: int,
    recency_days: int | None,
    client: httpx.AsyncClient,
    timeout_s: float,
) -> list[SearchResult]:
    try:
        async with asyncio.timeout(timeout_s):
            return await link.adapter.search(link.conn, query, n, recency_days, client)
    except TimeoutError as exc:
        raise SearchError("The search provider took too long.", "timeout") from exc
    except httpx.HTTPError as exc:
        raise SearchError("Could not reach the search provider.", "network") from exc


async def search_with_fallback(
    links: Sequence[Link],
    query: str,
    n: int = 10,
    recency_days: int | None = None,
    *,
    before_call: BeforeCall | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    sleep: Sleep = asyncio.sleep,
    retries: int = 2,
    timeout_s: float = 10.0,
) -> SearchOutcome:
    """Raises ``NoSearchProviderError`` with no providers, ``SearchUnavailableError`` when all
    fail, and whatever ``before_call`` raises (the cost cap) before any request is sent."""
    if not links:
        raise NoSearchProviderError("Add a search provider key first (Settings).")
    n = max(1, min(n, MAX_RESULTS))
    outcome = SearchOutcome(results=[], provider=None)
    answered = False
    async with httpx.AsyncClient(
        transport=transport,
        trust_env=False,  # no proxy settings or .netrc credentials
        follow_redirects=False,
        timeout=httpx.Timeout(timeout_s),
    ) as client:
        for link in links:
            name = link.conn.provider
            reason: str | None = None
            results: list[SearchResult] = []
            started = time.monotonic()
            for attempt in range(retries + 1):
                if before_call is not None:
                    await before_call(name, link.price)
                try:
                    results = await _one(link, query, n, recency_days, client, timeout_s)
                    reason = None if results else "no_results"
                    answered = True
                    break
                except SearchAuthError as exc:
                    reason = exc.reason
                    break
                except SearchError as exc:
                    reason = exc.reason
                    if exc.reason not in RETRYABLE or attempt == retries:
                        break
                    await sleep(0.5 * 3**attempt)
            latency = int((time.monotonic() - started) * 1000)
            ok = reason in (None, "no_results")
            # Providers bill answered requests; refused or failed calls cost nothing.
            cost = link.price if ok else Decimal(0)
            outcome.attempts.append(Attempt(name, ok, len(results), latency, cost, reason))
            if results:
                outcome.results, outcome.provider = results, name
                log.info("search_done", provider=name, latency_ms=latency, results=len(results))
                return outcome
            warning = f"{name}: {reason}"
            outcome.warnings.append(warning)
            log.warning("search_fallback", provider=name, reason=reason, latency_ms=latency)
    if not answered:
        raise SearchUnavailableError(outcome.attempts, outcome.warnings)
    return outcome  # every provider answered, none had results
