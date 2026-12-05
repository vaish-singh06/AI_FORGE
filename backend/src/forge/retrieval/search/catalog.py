"""Search (and page-renderer) providers FORGE knows. Addresses are fixed per preset: users
cannot point a search key at an address of their choice (AC-P1.4)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from forge.retrieval.search.base import SearchAdapter
from forge.retrieval.search.brave import BraveAdapter
from forge.retrieval.search.tavily import TavilyAdapter


@dataclass(frozen=True)
class SearchPreset:
    id: str
    name: str
    kind: str  # "search" or "extract"
    base_url: str
    #: Estimated cost of one request in USD. Check the provider's current pricing; estimates
    #: keep the run's cost cap honest, they are not invoices.
    price_per_call: Decimal
    #: Only offered outside staging/production, at the server-configured mock address.
    dev_only: bool = False


SEARCH_PRESETS: dict[str, SearchPreset] = {
    p.id: p
    for p in (
        SearchPreset("tavily", "Tavily", "search", "https://api.tavily.com", Decimal("0.008")),
        SearchPreset(
            "brave", "Brave Search", "search", "https://api.search.brave.com", Decimal("0.005")
        ),
        # Development only, served by the e2e mock server under SEARCH_MOCK_URL; ``base_url``
        # is the path below that address.
        SearchPreset(
            "mock", "Mock search A (development)", "search", "/tavily", Decimal("0"), dev_only=True
        ),
        SearchPreset(
            "mock-brave",
            "Mock search B (development)",
            "search",
            "/brave",
            Decimal("0"),
            dev_only=True,
        ),
        # Page renderers for JavaScript-only pages (P2): used only with explicit opt-in.
        SearchPreset("jina", "Jina Reader", "extract", "https://r.jina.ai", Decimal("0.002")),
    )
}

#: The mocks speak Tavily's and Brave's APIs, so the real adapters are exercised end to end.
ADAPTERS: dict[str, SearchAdapter] = {
    "tavily": TavilyAdapter(),
    "brave": BraveAdapter(),
    "mock": TavilyAdapter(),
    "mock-brave": BraveAdapter(),
}
