"""M3 P2: robots.txt, refusals, per-domain limits, extraction, dates, renderer opt-in
(AC-P2.1 to AC-P2.5)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from datetime import date

import httpx
import pytest

from forge.retrieval.dates import publish_date
from forge.retrieval.extract import PageText
from forge.retrieval.fetch import FetchError, FetchPolicy
from forge.retrieval.pages import RESEARCH_USER_AGENT, PageFetcher
from forge.retrieval.renderer import RenderError, jina_renderer
from forge.retrieval.robots import from_error, parse
from forge.retrieval.text import normalise, sha256_text

PUBLIC = "93.184.216.34"
TODAY = date(2026, 12, 5)
ARTICLE = (
    "<html><head><title>Invoice tools compared</title>"
    '<meta name="author" content="Asha Rao"></head><body><article><h1>Invoice tools</h1>'
    + "".join(
        f"<p>Open source invoicing tool number {i} lets small shops send bills, track payments "
        f"and export reports for tax season without paying for subscription {i}.</p>"
        for i in range(6)
    )
    + "<ul><li>Invoice Ninja</li><li>Crater</li></ul></article></body></html>"
)
SPA = (
    '<html><head><title>App</title><script src="a.js"></script><script src="b.js"></script>'
    '<script>window.x=1</script></head><body><div id="root"></div>'
    "<noscript>You need to enable JavaScript to run this app.</noscript></body></html>"
)


async def resolve(host: str, port: int) -> Sequence[str]:
    if host.endswith(".internal"):
        return ["10.0.0.7"]
    return [PUBLIC]


def html(body: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, headers={"content-type": "text/html"}, content=body.encode())


def site(
    pages: dict[str, Callable[[], httpx.Response]], seen: list[httpx.Request]
) -> httpx.MockTransport:
    """Routes on Host + path (the URL itself carries the pinned IP)."""

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        key = request.headers["Host"] + request.url.path
        return pages[key]() if key in pages else html("<p>missing</p>", 404)

    return httpx.MockTransport(handle)


def fetcher(t: httpx.AsyncBaseTransport, **kw: object) -> PageFetcher:
    return PageFetcher(FetchPolicy(timeout_s=5), resolver=resolve, transport=t, **kw)  # type: ignore[arg-type]


def robots(text: str) -> Callable[[], httpx.Response]:
    return lambda: httpx.Response(
        200, headers={"content-type": "text/plain"}, content=text.encode()
    )


# ---- AC-P2.1 refusals ----------------------------------------------------------------------
@pytest.mark.asyncio
async def test_private_file_and_robots_disallowed_are_refused() -> None:  # AC-M3.6, TC-M3.5
    seen: list[httpx.Request] = []
    t = site(
        {
            "news.example/robots.txt": robots("User-agent: *\nDisallow: /private/\n"),
            "news.example/public/a": lambda: html(ARTICLE),
        },
        seen,
    )
    f = fetcher(t)
    for url, reason in (
        ("http://127.0.0.1:8000/", "port"),
        ("http://127.0.0.1/", "private_address"),
        ("https://db.internal/", "private_address"),
        ("file:///etc/passwd", "scheme"),
        ("https://news.example/private/x", "robots"),
    ):
        out = await f.fetch(url)
        assert (out.status, out.reason) == ("refused", reason), url
        assert out.message
    assert (await f.fetch("https://news.example/public/a")).status == "ok"
    paths = [r.url.path for r in seen]
    assert "/private/x" not in paths and paths.count("/robots.txt") == 1  # cached per site
    assert all(r.headers["User-Agent"] == RESEARCH_USER_AGENT for r in seen)


@pytest.mark.asyncio
async def test_robots_rules_for_forge_and_wildcard() -> None:
    rules = parse("User-agent: FORGE-research\nDisallow: /\n\nUser-agent: *\nAllow: /\n")
    assert not rules.allows("https://a.example/x")
    rules = parse("User-agent: OtherBot\nDisallow: /\n")
    assert rules.allows("https://a.example/x")


@pytest.mark.parametrize(
    ("error", "allowed"),
    [
        (FetchError("x", "http_error", 404), True),  # RFC 9309: 4xx → no rules
        (FetchError("x", "http_error", 403), True),
        (FetchError("x", "media_type", 200), True),  # HTML instead of robots.txt
        (FetchError("x", "http_error", 503), False),  # 5xx → unreachable → disallow all
        (FetchError("x", "timeout"), False),
        (FetchError("x", "connect"), False),
        (FetchError("x", "private_address"), False),
    ],
)
def test_robots_fetch_failures_follow_rfc_9309(error: FetchError, allowed: bool) -> None:
    assert from_error(error).allows("https://a.example/page") is allowed


@pytest.mark.asyncio
async def test_robots_server_error_blocks_the_site() -> None:
    t = site(
        {
            "flaky.example/robots.txt": lambda: html("down", 503),
            "flaky.example/a": lambda: html(ARTICLE),
        },
        [],
    )
    out = await fetcher(t).fetch("https://flaky.example/a")
    assert (out.status, out.reason) == ("refused", "robots")


@pytest.mark.asyncio
async def test_redirect_to_private_address_is_a_refusal() -> None:
    t = site(
        {
            "r.example/robots.txt": robots(""),
            "r.example/go": lambda: httpx.Response(302, headers={"location": "http://10.0.0.1/"}),
        },
        [],
    )
    out = await fetcher(t).fetch("https://r.example/go")
    assert (out.status, out.reason) == ("refused", "private_address")


# ---- AC-P2.2 per-domain limit ----------------------------------------------------------------
@pytest.mark.asyncio
async def test_at_most_four_parallel_fetches_per_domain() -> None:
    active = {"now": 0, "max": 0}

    class Slow(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            active["now"] += 1
            active["max"] = max(active["max"], active["now"])
            await asyncio.sleep(0.05)
            active["now"] -= 1
            return html(ARTICLE)

    f = fetcher(Slow())
    outs = await asyncio.gather(*(f.fetch(f"https://busy.example/p{i}") for i in range(9)))
    assert all(o.status == "ok" for o in outs)
    assert active["max"] == 4
    assert f.robots_fetches == 1  # nine concurrent pages, one robots.txt read


@pytest.mark.asyncio
async def test_other_domains_are_not_held_back() -> None:
    started: list[str] = []

    class Mixed(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            started.append(request.headers["Host"])
            await asyncio.sleep(0.05)
            return html(ARTICLE)

    f = fetcher(Mixed())
    urls = [f"https://one.example/{i}" for i in range(6)] + ["https://two.example/x"]
    await asyncio.gather(*(f.fetch(u) for u in urls))
    assert "two.example" in started[:5]  # did not wait behind one.example's queue


@pytest.mark.asyncio
async def test_hanging_page_times_out_and_waiting_does_not_count() -> None:
    """The per-fetch timeout covers the fetch itself, not the wait for a domain slot."""

    class Hang(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/robots.txt":
                return httpx.Response(404)
            if request.url.path == "/hang":
                await asyncio.sleep(10)
            await asyncio.sleep(0.15)
            return html(ARTICLE)

    f = PageFetcher(FetchPolicy(timeout_s=0.3), resolver=resolve, transport=Hang(), per_domain=1)
    hung = await f.fetch("https://slow.example/hang")
    assert hung.status == "unavailable" and hung.reason == "timeout"
    # Three queued pages on one slot: each waits up to 0.3 s, yet none times out.
    outs = await asyncio.gather(*(f.fetch(f"https://slow.example/p{i}") for i in range(3)))
    assert [o.status for o in outs] == ["ok", "ok", "ok"]


# ---- extraction, metadata, unavailable reasons ----------------------------------------------
@pytest.mark.asyncio
async def test_article_gives_clean_text_with_headings_lists_and_metadata() -> None:
    t = site(
        {"blog.example/robots.txt": robots(""), "blog.example/post": lambda: html(ARTICLE)}, []
    )
    out = await fetcher(t).fetch("https://blog.example/post")
    assert out.status == "ok" and out.page is not None
    page = out.page
    assert page.text.startswith("# Invoice tools")
    assert "- Invoice Ninja" in page.text and "<p>" not in page.text
    assert page.title in {"Invoice tools compared", "Invoice tools"} and page.author == "Asha Rao"
    assert page.extractor == "trafilatura" and out.final_url == "https://blog.example/post"
    assert page.text == normalise(page.text)  # stored exactly as hashed


@pytest.mark.parametrize(
    ("status", "reason"),
    [(403, "blocked"), (429, "blocked"), (402, "paywall"), (404, "not_found"), (500, "error")],
)
@pytest.mark.asyncio
async def test_http_errors_are_unavailable_with_a_reason(status: int, reason: str) -> None:
    t = site({"x.example/robots.txt": robots(""), "x.example/a": lambda: html("no", status)}, [])
    out = await fetcher(t).fetch("https://x.example/a")
    assert (out.status, out.reason, out.http_status) == ("unavailable", reason, status)


@pytest.mark.asyncio
async def test_paywall_and_too_short_pages() -> None:
    wall = "<html><body><p>Subscribe to continue reading.</p></body></html>"
    tiny = "<html><body><p>Hi.</p></body></html>"
    t = site(
        {
            "p.example/robots.txt": robots(""),
            "p.example/wall": lambda: html(wall),
            "p.example/tiny": lambda: html(tiny),
        },
        [],
    )
    f = fetcher(t)
    assert (await f.fetch("https://p.example/wall")).reason == "paywall"
    assert (await f.fetch("https://p.example/tiny")).reason == "too_short"


# ---- AC-P2.3 / AC-P2.5 JavaScript pages and the renderer -----------------------------------
@pytest.mark.asyncio
async def test_js_page_unavailable_without_opt_in_and_renderer_never_called() -> None:
    calls: list[str] = []

    async def renderer(url: str) -> PageText:  # would be the opted-in renderer
        calls.append(url)
        raise AssertionError("must not be called")

    t = site({"spa.example/robots.txt": robots(""), "spa.example/": lambda: html(SPA)}, [])
    out = await fetcher(t).fetch("https://spa.example/")
    assert (out.status, out.reason) == ("unavailable", "js_required")
    assert calls == []


@pytest.mark.asyncio
async def test_js_page_rendered_with_opt_in_names_the_renderer() -> None:  # TC-M3.3
    seen: list[httpx.Request] = []
    rendered = "Pricing\n\n" + "The Pro plan costs 12 dollars a month per user. " * 10

    def jina(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, text=rendered)

    render = jina_renderer("jina-key", httpx.MockTransport(jina), base="https://r.jina.test/")
    t = site({"spa.example/robots.txt": robots(""), "spa.example/": lambda: html(SPA)}, [])
    out = await fetcher(t, renderer=render).fetch("https://spa.example/")
    assert out.status == "ok" and out.page is not None
    assert out.page.extractor == "jina-reader"
    assert out.page.date_source == "unknown" and out.page.published_at is None
    assert str(seen[0].url) == "https://r.jina.test/https://spa.example/"
    assert seen[0].headers["Authorization"] == "Bearer jina-key"


@pytest.mark.asyncio
async def test_renderer_failures_leave_the_page_unavailable() -> None:
    for response in (httpx.Response(401), httpx.Response(500), httpx.Response(200, text="short")):
        render = jina_renderer(
            "k", httpx.MockTransport(lambda r, resp=response: resp), base="https://r.jina.test/"
        )
        t = site({"spa.example/robots.txt": robots(""), "spa.example/": lambda: html(SPA)}, [])
        out = await fetcher(t, renderer=render).fetch("https://spa.example/")
        assert (out.status, out.reason) == ("unavailable", "js_required")
    with pytest.raises(RenderError):
        big = httpx.Response(200, content=b"x" * (2 * 1024 * 1024 + 10))
        await jina_renderer("k", httpx.MockTransport(lambda r: big), base="https://r.jina.test/")(
            "https://a.example/"
        )


# ---- AC-P2.4 dates -------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("markup", "expected", "source"),
    [
        ('<script type="application/ld+json">{"@type":"NewsArticle","datePublished":'
         '"2026-03-04T08:00:00+05:30"}</script>', date(2026, 3, 4), "json_ld"),
        ('<script type="application/ld+json">{"@graph":[{"@type":"WebSite"},{"@type":'
         '"BlogPosting","datePublished":"2025-12-01"}]}</script>', date(2025, 12, 1), "json_ld"),
        ('<meta property="article:published_time" content="2024-07-09T10:00:00Z">',
         date(2024, 7, 9), "meta"),
        ('<article><time datetime="2023-02-01">1 Feb</time><p>x</p></article>',
         date(2023, 2, 1), "time_tag"),
    ],
)  # fmt: skip
def test_dates_from_markup(markup: str, expected: date, source: str) -> None:
    page = f"<html><head>{markup}</head><body>{markup}<p>text</p></body></html>"
    assert publish_date(page, TODAY) == (expected, source)


@pytest.mark.parametrize(
    "markup",
    [
        "",  # landing page, no date anywhere
        '<meta property="article:published_time" content="2031-01-01">',  # future
        '<meta property="article:published_time" content="1970-01-01">',  # before 1995
        '<meta property="article:published_time" content="next tuesday">',  # junk
        '<script type="application/ld+json">{"@type":"NewsArticle","datePublished":"soon"}'
        "</script>",
        '<script type="application/ld+json">{broken json</script>',
        "<p>Copyright 2026. Updated 3 days ago.</p>",  # free text is never parsed
    ],
)
def test_no_reliable_date_means_unknown(markup: str) -> None:
    page = f"<html><head>{markup}</head><body>{markup}<p>Welcome to our product.</p></body></html>"
    assert publish_date(page, TODAY) == (None, "unknown")


@pytest.mark.asyncio
async def test_unknown_date_never_falls_back_to_fetch_date() -> None:  # AC-M3.5, TC-M3.6
    t = site({"l.example/robots.txt": robots(""), "l.example/": lambda: html(ARTICLE)}, [])
    out = await fetcher(t).fetch("https://l.example/")
    assert out.page is not None
    assert (out.page.published_at, out.page.date_source) == (None, "unknown")


def test_normalise_is_stable_and_hash_matches() -> None:
    raw = "Café  \r\nline two \n\n\n\nend\x00 "
    text = normalise(raw)
    assert text == "Café\nline two\n\nend"
    assert normalise(text) == text
    assert sha256_text(text) == sha256_text(normalise(raw))
