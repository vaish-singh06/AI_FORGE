"""Tavily Search API (https://docs.tavily.com): POST /search with a bearer key."""

from __future__ import annotations

import httpx

from forge.contracts.retrieval import SearchResult
from forge.retrieval.search.base import (
    SearchConnection,
    SearchError,
    check_response,
    results_from,
)


class TavilyAdapter:
    async def search(
        self,
        conn: SearchConnection,
        query: str,
        n: int,
        recency_days: int | None,
        client: httpx.AsyncClient,
    ) -> list[SearchResult]:
        body: dict[str, object] = {"query": query, "max_results": n, "search_depth": "basic"}
        if recency_days:
            body["days"] = recency_days
            body["topic"] = "news"  # Tavily applies ``days`` to the news topic
        response = await client.post(
            f"{conn.base_url.rstrip('/')}/search",
            json=body,
            headers={"Authorization": f"Bearer {conn.api_key or ''}"},
        )
        data = check_response(response)
        items = data.get("results") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise SearchError("The search provider sent an unexpected answer.", "bad_response")
        return results_from(conn.provider, items, "url", "title", "content", ("published_date",), n)
