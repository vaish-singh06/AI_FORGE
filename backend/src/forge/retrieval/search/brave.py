"""Brave Search API (https://api-dashboard.search.brave.com): GET /res/v1/web/search."""

from __future__ import annotations

import httpx

from forge.contracts.retrieval import SearchResult
from forge.retrieval.search.base import (
    SearchConnection,
    SearchError,
    check_response,
    results_from,
)


def freshness(recency_days: int | None) -> str | None:
    """Brave's buckets: past day, week, month, year."""
    if not recency_days:
        return None
    for limit, code in ((1, "pd"), (7, "pw"), (31, "pm"), (366, "py")):
        if recency_days <= limit:
            return code
    return None


class BraveAdapter:
    async def search(
        self,
        conn: SearchConnection,
        query: str,
        n: int,
        recency_days: int | None,
        client: httpx.AsyncClient,
    ) -> list[SearchResult]:
        params: dict[str, str | int] = {"q": query, "count": min(n, 20)}
        if code := freshness(recency_days):
            params["freshness"] = code
        response = await client.get(
            f"{conn.base_url.rstrip('/')}/res/v1/web/search",
            params=params,
            headers={"X-Subscription-Token": conn.api_key or "", "Accept": "application/json"},
        )
        data = check_response(response)
        web = data.get("web") if isinstance(data, dict) else None
        items = web.get("results") if isinstance(web, dict) else None
        if items is None and isinstance(data, dict) and "web" not in data:
            items = []  # Brave omits ``web`` when nothing matched
        if not isinstance(items, list):
            raise SearchError("The search provider sent an unexpected answer.", "bad_response")
        return results_from(conn.provider, items, "url", "title", "description", ("page_age",), n)
