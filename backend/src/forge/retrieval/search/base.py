"""The search provider interface and its errors (M3 P1).

An adapter turns one provider's REST API into ``SearchResult`` contracts. Adapters never log the
query (it can describe a user's private idea) and never keep HTML: titles and snippets are
reduced to plain text and capped.
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Protocol

import httpx

from forge.contracts.retrieval import SearchResult

MAX_RESULTS = 20
_TAG = re.compile(r"<[^>]{0,500}>")
_SPACE = re.compile(r"\s+")


class SearchError(Exception):
    """The provider failed (network, 5xx, bad response). ``reason`` is a short code for logs."""

    def __init__(self, message: str, reason: str = "error") -> None:
        super().__init__(message)
        self.reason = reason


class SearchAuthError(SearchError):
    def __init__(self, message: str = "The search provider rejected the API key.") -> None:
        super().__init__(message, "auth_rejected")


class SearchRateLimitedError(SearchError):
    def __init__(self) -> None:
        super().__init__("The search provider is rate limiting requests.", "rate_limited")


@dataclass(frozen=True)
class SearchConnection:
    provider: str
    base_url: str
    api_key: str | None


class SearchAdapter(Protocol):
    async def search(
        self,
        conn: SearchConnection,
        query: str,
        n: int,
        recency_days: int | None,
        client: httpx.AsyncClient,
    ) -> list[SearchResult]: ...


def plain(text: Any, limit: int) -> str:
    """Untrusted provider text → plain, single-spaced, capped (no HTML survives)."""
    if not isinstance(text, str):
        return ""
    return _SPACE.sub(" ", html.unescape(_TAG.sub(" ", text))).strip()[:limit]


def parse_date(value: Any) -> date | None:
    """ISO dates and timestamps only; anything else (e.g. "2 days ago") is unknown."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None


def results_from(
    provider: str, items: list[dict[str, Any]], url_key: str, title_key: str, snippet_key: str,
    date_keys: tuple[str, ...], n: int,
) -> list[SearchResult]:  # fmt: skip
    """Shared mapping; items without an http(s) URL are dropped, ranks are 1…k in order."""
    out: list[SearchResult] = []
    for item in items:
        url = item.get(url_key)
        if not isinstance(url, str) or not url.startswith(("http://", "https://")):
            continue
        if len(url) > 2048:
            continue
        published = next((d for k in date_keys if (d := parse_date(item.get(k)))), None)
        out.append(
            SearchResult(
                url=url,
                title=plain(item.get(title_key), 500),
                snippet=plain(item.get(snippet_key), 2000),
                provider=provider,
                rank=len(out) + 1,
                published_at=published,
            )
        )
        if len(out) >= n:
            break
    return out


def check_response(response: httpx.Response) -> Any:
    if response.status_code in (401, 403):
        raise SearchAuthError
    if response.status_code == 429:
        raise SearchRateLimitedError
    if response.status_code >= 500:
        raise SearchError(f"The search provider failed ({response.status_code}).", "server_error")
    if response.status_code != 200:
        raise SearchError(f"The search provider refused the request ({response.status_code}).")
    try:
        return response.json()
    except ValueError as exc:
        raise SearchError("The search provider sent an unreadable answer.", "bad_response") from exc
