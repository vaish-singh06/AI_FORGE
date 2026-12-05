"""Retrieval service: the user's search keys, the cost cap and the search ledger (M3).

Searches run with the user's own keys (ADR-012/014), in the order the keys were added. Inside a
run, each provider call is checked against the run's cost cap **before** it is sent, and its cost
is added to the run after. Every attempt becomes a ``search_calls`` row holding a hash of the
query, never the query itself.
"""

from __future__ import annotations

import hashlib
import uuid
from decimal import Decimal
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core import secrets
from forge.core.config import Settings
from forge.core.logging import get_logger
from forge.models import ProviderCredential, Run, SearchCall
from forge.models.providers import secret_context
from forge.pipeline.events import emit
from forge.retrieval.fetch import Resolver, system_resolver
from forge.retrieval.pages import PageFetcher
from forge.retrieval.renderer import Renderer, jina_renderer
from forge.retrieval.search.base import SearchConnection
from forge.retrieval.search.catalog import ADAPTERS, SEARCH_PRESETS
from forge.retrieval.search.chain import (
    Attempt,
    Link,
    SearchOutcome,
    SearchUnavailableError,
    search_with_fallback,
)
from forge.retrieval.transport import PinnedTransport

log = get_logger("forge.retrieval")
MAX_QUERY = 400


class SearchCostCapError(Exception):
    """The next search call would take the run over its cost cap."""


def query_hash(query: str) -> str:
    return hashlib.sha256(" ".join(query.lower().split()).encode()).hexdigest()


def preset_available(settings: Settings, preset_id: str) -> bool:
    preset = SEARCH_PRESETS.get(preset_id)
    if preset is None:
        return False
    if preset.dev_only:
        return not settings.is_production_like and bool(settings.search_mock_url)
    return True


def search_transport(settings: Settings) -> httpx.AsyncBaseTransport:
    """Pinned, public-only transport for search APIs (D18). Outside staging/production the mock
    server's host is allowed by name."""
    allowed: set[str] = set()
    if not settings.is_production_like:
        allowed |= set(settings.fetch_allowed_hosts)
        if settings.search_mock_url:
            allowed.add(urlsplit(settings.search_mock_url).hostname or "")
    return PinnedTransport(allowed - {""})


def preset_base_url(settings: Settings, preset_id: str) -> str:
    preset = SEARCH_PRESETS[preset_id]
    if preset.dev_only:
        return (settings.search_mock_url or "").rstrip("/") + preset.base_url
    return preset.base_url


async def search_links(db: AsyncSession, settings: Settings, user_id: uuid.UUID) -> list[Link]:
    """The user's valid search keys as chain links, oldest first (the first added is primary)."""
    rows = await db.scalars(
        select(ProviderCredential)
        .where(
            ProviderCredential.user_id == user_id,
            ProviderCredential.kind == "search",
            ProviderCredential.status == "valid",
        )
        .order_by(ProviderCredential.created_at, ProviderCredential.id)
    )
    links = []
    for cred in rows:
        if not preset_available(settings, cred.provider):
            continue
        key = None
        if cred.key_ciphertext is not None:
            try:
                key = secrets.decrypt(
                    settings, cred.key_ciphertext, secret_context(user_id, cred.provider)
                )
            except secrets.SecretsError:
                log.warning("search_key_unreadable", provider=cred.provider)
                continue
        conn = SearchConnection(cred.provider, preset_base_url(settings, cred.provider), key)
        price = SEARCH_PRESETS[cred.provider].price_per_call
        links.append(Link(conn, ADAPTERS[cred.provider], price))
    return links


async def run_search(
    sf: async_sessionmaker[AsyncSession],
    settings: Settings,
    *,
    user_id: uuid.UUID,
    query: str,
    run_id: uuid.UUID | None = None,
    n: int = 10,
    recency_days: int | None = None,
    links: list[Link] | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
) -> SearchOutcome:
    """Search with fallback and record every attempt. Raises ``SearchCostCapError``,
    ``NoSearchProviderError`` or ``SearchUnavailableError`` (attempts are recorded first)."""
    query = " ".join(query.split())[:MAX_QUERY]
    digest = query_hash(query)
    if links is None:
        async with sf() as db:
            links = await search_links(db, settings, user_id)

    async def before_call(provider: str, price: Decimal) -> None:
        if run_id is None:
            return
        async with sf() as db, db.begin():
            run = await db.get(Run, run_id, with_for_update=True)
            if run is None:
                raise SearchCostCapError("The run no longer exists.")
            if run.cost_usd + price <= run.cost_cap_usd:
                return
            message = (
                f"The next search (US${price}) would exceed the run's cap: "
                f"spent US${run.cost_usd} of US${run.cost_cap_usd}."
            )
            db.add(
                SearchCall(
                    user_id=user_id,
                    run_id=run_id,
                    provider=provider,
                    query_sha256=digest,
                    ok=False,
                    fallback_reason="budget",
                )
            )
        raise SearchCostCapError(message)  # after commit: the refusal is recorded

    try:
        outcome = await search_with_fallback(
            links,
            query,
            n,
            recency_days,
            before_call=before_call,
            transport=transport or search_transport(settings),
            timeout_s=settings.search_timeout_s,
        )
    except SearchUnavailableError as exc:
        await _record(sf, user_id, run_id, digest, exc.attempts)
        raise
    await _record(sf, user_id, run_id, digest, outcome.attempts)
    return outcome


async def _record(
    sf: async_sessionmaker[AsyncSession],
    user_id: uuid.UUID,
    run_id: uuid.UUID | None,
    digest: str,
    attempts: list[Attempt],
) -> None:
    async with sf() as db, db.begin():
        for a in attempts:
            db.add(
                SearchCall(
                    user_id=user_id,
                    run_id=run_id,
                    provider=a.provider,
                    query_sha256=digest,
                    result_count=a.result_count,
                    latency_ms=a.latency_ms,
                    cost_usd=a.cost,
                    ok=a.ok,
                    fallback_reason=a.fallback_reason,
                )
            )
        cost = sum((a.cost for a in attempts), Decimal(0))
        if run_id is not None and cost:
            total = await db.scalar(
                update(Run)
                .where(Run.id == run_id)
                .values(cost_usd=Run.cost_usd + cost)
                .returning(Run.cost_usd)
            )
            await emit(
                db,
                run_id,
                "cost_update",
                message=f"search: US${cost}",
                data={"call_cost_usd": str(cost), "run_cost_usd": str(total), "agent": "search"},
            )


# ---- pages for a run (M3 P3) ----------------------------------------------------------------
async def renderer_for_run(
    db: AsyncSession,
    settings: Settings,
    run: Run,
    owner_id: uuid.UUID,
    transport: httpx.AsyncBaseTransport | None = None,
) -> Renderer | None:
    """The owner's JavaScript renderer, only if the run opted in **and** the owner saved a
    renderer key (ADR-014 D13). Otherwise ``None``: JS-only pages stay ``js_required``."""
    if not run.js_renderer_opt_in:
        return None
    cred = await db.scalar(
        select(ProviderCredential)
        .where(
            ProviderCredential.user_id == owner_id,
            ProviderCredential.kind == "extract",
            ProviderCredential.status == "valid",
        )
        .order_by(ProviderCredential.created_at)
        .limit(1)
    )
    if cred is None or not cred.key_ciphertext:
        return None
    try:
        key = secrets.decrypt(
            settings, cred.key_ciphertext, secret_context(owner_id, cred.provider)
        )
    except secrets.SecretsError:
        log.warning("renderer_key_unreadable", provider=cred.provider)
        return None
    base = preset_base_url(settings, cred.provider).rstrip("/") + "/"
    return jina_renderer(key, transport or search_transport(settings), base=base)


async def page_fetcher_for_run(
    db: AsyncSession,
    settings: Settings,
    run: Run,
    owner_id: uuid.UUID,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    resolver: Resolver = system_resolver,
) -> PageFetcher:
    from forge.intake.service import fetch_policy  # local: intake imports retrieval

    renderer = await renderer_for_run(db, settings, run, owner_id, transport)
    return PageFetcher(
        fetch_policy(settings), resolver=resolver, transport=transport, renderer=renderer
    )
