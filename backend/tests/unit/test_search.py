"""M3 P1: search adapters and the fallback chain (AC-P1.1, AC-P1.2, AC-P1.4)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal

import httpx
import pytest

from forge.core.logging import configure_logging
from forge.retrieval.search.base import SearchConnection, parse_date, plain
from forge.retrieval.search.brave import BraveAdapter, freshness
from forge.retrieval.search.chain import (
    Link,
    NoSearchProviderError,
    SearchUnavailableError,
    search_with_fallback,
)
from forge.retrieval.search.tavily import TavilyAdapter

# Fake test-only keys, built at runtime so secret scanners do not mistake them for real ones.
T_KEY = "-".join(("tvly", "secret", "1" * 6))
B_KEY = "-".join(("brave", "secret", "2" * 6))
TAVILY = SearchConnection("tavily", "https://api.tavily.test", T_KEY)
BRAVE = SearchConnection("brave", "https://api.brave.test", B_KEY)
Handler = Callable[[httpx.Request], httpx.Response]


def tavily_results(k: int) -> dict[str, object]:
    return {
        "results": [
            {
                "url": f"https://site{i}.example/page",
                "title": f"<b>Invoice tool {i}</b>",
                "content": f"Open source invoicing &amp; billing {i}",
                "published_date": "2026-11-0" + str(1 + i % 9),
            }
            for i in range(k)
        ]
    }


def brave_results(k: int) -> dict[str, object]:
    return {
        "web": {
            "results": [
                {
                    "url": f"https://brave{i}.example/",
                    "title": f"Brave {i}",
                    "description": f"desc {i}",
                    "page_age": "2026-10-01T10:00:00",
                }
                for i in range(k)
            ]
        }
    }


def router(routes: dict[str, Handler], seen: list[httpx.Request]) -> httpx.MockTransport:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return routes[request.url.host](request)

    return httpx.MockTransport(handle)


async def _no_sleep(_s: float) -> None:
    return None


def links(*names: str) -> list[Link]:
    table = {
        "tavily": Link(TAVILY, TavilyAdapter(), Decimal("0.008")),
        "brave": Link(BRAVE, BraveAdapter(), Decimal("0.005")),
    }
    return [table[n] for n in names]


@pytest.mark.asyncio
async def test_primary_returns_five_or_more_with_provider_rank_snippet() -> None:  # AC-P1.1
    seen: list[httpx.Request] = []
    t = router({"api.tavily.test": lambda r: httpx.Response(200, json=tavily_results(8))}, seen)
    out = await search_with_fallback(
        links("tavily", "brave"), "open source invoice software", 10, transport=t
    )
    assert out.provider == "tavily" and len(out.results) == 8
    first = out.results[0]
    assert (first.provider, first.rank, first.title) == ("tavily", 1, "Invoice tool 0")
    assert first.snippet == "Open source invoicing & billing 0"  # HTML stripped and unescaped
    assert first.published_at == date(2026, 11, 1)
    assert [r.rank for r in out.results] == list(range(1, 9))
    body = json.loads(seen[0].content)
    assert body == {"query": "open source invoice software", "max_results": 10,
                    "search_depth": "basic"}  # fmt: skip
    assert seen[0].headers["Authorization"] == f"Bearer {T_KEY}"
    assert len(seen) == 1  # the fallback was not called
    assert out.attempts[0].ok and out.attempts[0].cost == Decimal("0.008")


@pytest.mark.parametrize(
    ("primary", "reason"),
    [
        (lambda r: httpx.Response(401, json={"detail": "bad key"}), "auth_rejected"),
        (lambda r: httpx.Response(503), "server_error"),
        (lambda r: httpx.Response(200, json={"results": []}), "no_results"),
        (lambda r: httpx.Response(200, content=b"<html>"), "bad_response"),
        (lambda r: httpx.Response(429), "rate_limited"),
    ],
)
@pytest.mark.asyncio
async def test_fallback_when_primary_fails(primary: Handler, reason: str) -> None:  # AC-P1.2
    seen: list[httpx.Request] = []
    t = router(
        {
            "api.tavily.test": primary,
            "api.brave.test": lambda r: httpx.Response(200, json=brave_results(6)),
        },
        seen,
    )
    out = await search_with_fallback(
        links("tavily", "brave"), "q", 10, transport=t, sleep=_no_sleep
    )
    assert out.provider == "brave" and len(out.results) == 6
    assert out.warnings == [f"tavily: {reason}"]
    assert out.attempts[0].fallback_reason == reason
    assert out.attempts[0].cost == (Decimal("0.008") if reason == "no_results" else 0)
    brave_req = next(r for r in seen if r.url.host == "api.brave.test")
    assert brave_req.headers["X-Subscription-Token"] == B_KEY
    retries = sum(r.url.host == "api.tavily.test" for r in seen)
    assert retries == (3 if reason in ("server_error", "rate_limited") else 1)


@pytest.mark.asyncio
async def test_timeout_and_network_errors_fall_back() -> None:  # AC-P1.2
    def slow(_r: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    def down(_r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    for broken, reason in ((slow, "network"), (down, "network")):
        t = router(
            {
                "api.tavily.test": broken,
                "api.brave.test": lambda r: httpx.Response(200, json=brave_results(5)),
            },
            [],
        )
        out = await search_with_fallback(
            links("tavily", "brave"), "q", transport=t, sleep=_no_sleep
        )
        assert out.provider == "brave" and out.warnings == [f"tavily: {reason}"]


@pytest.mark.asyncio
async def test_hard_timeout_counts_as_timeout() -> None:
    import asyncio

    class Hang(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            await asyncio.sleep(5)
            raise AssertionError("not reached")

    with pytest.raises(SearchUnavailableError) as err:
        await search_with_fallback(
            links("tavily"), "q", transport=Hang(), sleep=_no_sleep, timeout_s=0.05
        )
    assert err.value.warnings == ["tavily: timeout"]
    assert len(err.value.attempts) == 1


@pytest.mark.asyncio
async def test_all_fail_raises_with_reasons_and_none_configured() -> None:
    t = router(
        {
            "api.tavily.test": lambda r: httpx.Response(401),
            "api.brave.test": lambda r: httpx.Response(403),
        },
        [],
    )
    with pytest.raises(SearchUnavailableError) as err:
        await search_with_fallback(links("tavily", "brave"), "q", transport=t)
    assert err.value.warnings == ["tavily: auth_rejected", "brave: auth_rejected"]
    with pytest.raises(NoSearchProviderError):
        await search_with_fallback([], "q")


@pytest.mark.asyncio
async def test_all_empty_returns_empty_outcome() -> None:
    t = router(
        {
            "api.tavily.test": lambda r: httpx.Response(200, json={"results": []}),
            "api.brave.test": lambda r: httpx.Response(200, json={"query": {}}),
        },
        [],
    )
    out = await search_with_fallback(links("tavily", "brave"), "q", transport=t)
    assert out.results == [] and out.provider is None
    assert out.warnings == ["tavily: no_results", "brave: no_results"]


@pytest.mark.asyncio
async def test_before_call_runs_before_every_request() -> None:
    class CapError(Exception):
        pass

    calls: list[tuple[str, Decimal]] = []

    async def cap(provider: str, price: Decimal) -> None:
        calls.append((provider, price))
        raise CapError

    seen: list[httpx.Request] = []
    t = router({"api.tavily.test": lambda r: httpx.Response(200, json=tavily_results(5))}, seen)
    with pytest.raises(CapError):
        await search_with_fallback(links("tavily"), "q", transport=t, before_call=cap)
    assert calls == [("tavily", Decimal("0.008"))] and seen == []  # refused before sending


@pytest.mark.asyncio
async def test_brave_parameters_and_result_mapping() -> None:
    seen: list[httpx.Request] = []
    t = router({"api.brave.test": lambda r: httpx.Response(200, json=brave_results(3))}, seen)
    out = await search_with_fallback(links("brave"), "lab booking", 25, 7, transport=t)
    params = dict(seen[0].url.params)
    assert params == {"q": "lab booking", "count": "20", "freshness": "pw"}
    assert out.results[0].published_at == date(2026, 10, 1)
    assert (freshness(None), freshness(1), freshness(30), freshness(365), freshness(900)) == (
        None, "pd", "pm", "py", None,
    )  # fmt: skip


@pytest.mark.asyncio
async def test_tavily_recency_uses_days() -> None:
    seen: list[httpx.Request] = []
    t = router({"api.tavily.test": lambda r: httpx.Response(200, json=tavily_results(5))}, seen)
    await search_with_fallback(links("tavily"), "q", 5, 30, transport=t)
    body = json.loads(seen[0].content)
    assert body["days"] == 30 and body["topic"] == "news"


def test_untrusted_text_is_plain_and_capped() -> None:  # AC-P1.4
    assert plain("<script>alert(1)</script>Hi &lt;there&gt;", 100) == "alert(1) Hi <there>"
    assert plain("x" * 5000, 2000) == "x" * 2000
    assert plain(None, 10) == ""
    assert parse_date("3 days ago") is None
    assert parse_date("2026-02-30") is None
    assert parse_date("2026-01-02T00:00:00Z") == date(2026, 1, 2)


@pytest.mark.asyncio
async def test_bad_urls_dropped_and_ranks_stay_dense() -> None:
    data = {
        "results": [
            {"url": "javascript:alert(1)", "title": "x"},
            {"url": "https://ok.example/", "title": "ok"},
            {"url": "https://" + "a" * 2100, "title": "long"},
            {"url": "https://ok2.example/", "title": "ok2"},
        ]
    }
    t = router({"api.tavily.test": lambda r: httpx.Response(200, json=data)}, [])
    out = await search_with_fallback(links("tavily"), "q", transport=t)
    assert [(r.url, r.rank) for r in out.results] == [
        ("https://ok.example/", 1),
        ("https://ok2.example/", 2),
    ]


@pytest.mark.asyncio
async def test_logs_carry_provider_and_counts_but_no_query_or_key(
    capsys: pytest.CaptureFixture[str],
) -> None:  # AC-P1.4: tested at INFO, capture proven
    configure_logging("INFO")
    try:
        t = router(
            {
                "api.tavily.test": lambda r: httpx.Response(401),
                "api.brave.test": lambda r: httpx.Response(200, json=brave_results(5)),
            },
            [],
        )
        await search_with_fallback(links("tavily", "brave"), "zorblax secret idea", transport=t)
        logs = capsys.readouterr().out
    finally:
        configure_logging("WARNING")
    assert "search_fallback" in logs and "search_done" in logs and "auth_rejected" in logs
    assert "zorblax" not in logs
    assert "tvly-secret" not in logs and "brave-secret" not in logs
