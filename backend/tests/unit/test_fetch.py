"""M2 P1 (AC-P1.4): the safe fetcher refuses every SSRF trick and pins the checked IP."""

from __future__ import annotations

import asyncio
import ipaddress
from collections.abc import AsyncIterator, Sequence

import httpx
import pytest

from forge.retrieval.fetch import (
    USER_AGENT,
    FetchError,
    FetchPolicy,
    check_url,
    fetch,
    is_public,
)

pytestmark = pytest.mark.asyncio
PUBLIC = "93.184.216.34"
HTML = b"<html><head><title>Idea</title></head><body><p>Hello</p></body></html>"


class Resolver:
    """Fake DNS: a fixed table, optionally changing answers on later calls (rebinding)."""

    def __init__(self, table: dict[str, list[list[str]]]) -> None:
        self.table = table
        self.calls: list[str] = []

    async def __call__(self, host: str, port: int) -> Sequence[str]:
        self.calls.append(host)
        answers = self.table.get(host)
        if answers is None:
            raise OSError("NXDOMAIN")
        n = sum(1 for h in self.calls if h == host) - 1
        return answers[min(n, len(answers) - 1)]


def ok(content: bytes = HTML, media: str = "text/html; charset=utf-8") -> httpx.Response:
    return httpx.Response(200, headers={"content-type": media}, content=content)


def transport(handler):  # type: ignore[no-untyped-def]
    return httpx.MockTransport(handler)


def dns(**hosts: str) -> Resolver:
    return Resolver({h.replace("_", "."): [[ip]] for h, ip in hosts.items()})


# ---- address classification -------------------------------------------------------------
@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # cloud metadata
        "100.64.0.1",  # CGNAT
        "0.0.0.0",  # noqa: S104 - a value under test, not a bind address
        "224.0.0.1",  # multicast
        "255.255.255.255",
        "198.18.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "fd00:ec2::254",  # AWS IPv6 metadata
        "::ffff:127.0.0.1",  # IPv4-mapped
        "::ffff:169.254.169.254",
        "64:ff9b::7f00:1",  # NAT64 of 127.0.0.1
        "2002:7f00:1::",  # 6to4 of 127.0.0.1
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",  # Teredo
        "ff02::1",
    ],
)
async def test_non_public_addresses(ip: str) -> None:
    assert not is_public(ipaddress.ip_address(ip))


@pytest.mark.parametrize("ip", [PUBLIC, "1.1.1.1", "2606:4700:4700::1111", "64:ff9b::808:808"])
async def test_public_addresses(ip: str) -> None:
    assert is_public(ipaddress.ip_address(ip))


# ---- URL refusals --------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://127.0.0.1/", "private or local"),
        ("http://10.0.0.8/admin", "private or local"),
        ("http://169.254.169.254/latest/meta-data/", "private or local"),
        ("http://[::1]/", "private or local"),
        ("http://[::ffff:127.0.0.1]/", "private or local"),
        ("http://[::ffff:a00:1]/", "private or local"),
        ("http://0x7f000001/", "Could not find"),  # not an IP literal for us; DNS fails
        ("http://example.com:22/", "standard web ports"),
        ("https://example.com:8443/", "standard web ports"),
        ("file:///etc/passwd", "Only http"),
        ("ftp://example.com/x", "Only http"),
        ("gopher://example.com/", "Only http"),
        ("javascript:alert(1)", "Only http"),
        ("http://user:pass@example.com/", "user name or password"),
        ("http://:80/", "Only http"),
        ("http://example.com:99999/", "not a valid"),
        ("http://internal.test/", "private or local"),  # DNS name → private address
        ("http://mixed.test/", "private or local"),  # one public + one private answer
        ("http://nowhere.test/", "Could not find"),
    ],
)
async def test_refused_urls(url: str, message: str) -> None:
    resolver = Resolver(
        {
            "example.com": [[PUBLIC]],
            "internal.test": [["192.168.0.10"]],
            "mixed.test": [[PUBLIC, "10.0.0.1"]],
        }
    )
    with pytest.raises(FetchError, match=message):
        await fetch(url, resolver=resolver, transport=transport(lambda r: ok()))


async def test_allowed_hosts_skip_only_the_address_rule() -> None:
    policy = FetchPolicy(allowed_hosts=frozenset({"mock.test"}))
    target = await check_url("http://mock.test/page", policy, dns(mock_test="127.0.0.1"))
    assert str(target.ip) == "127.0.0.1"
    assert (
        await check_url("http://mock.test:8080/", policy, dns(mock_test="127.0.0.1"))
    ).port == 8080
    with pytest.raises(FetchError, match="standard web ports"):
        await check_url("http://example.com:8080/", policy, dns(example_com=PUBLIC))
    with pytest.raises(FetchError, match="private"):
        await check_url("http://other.test/", policy, dns(other_test="127.0.0.1"))


# ---- pinning, redirects, headers ---------------------------------------------------------
async def test_connection_is_pinned_to_the_checked_ip() -> None:
    """DNS rebinding: the second answer is private, but we never ask twice per hop."""
    resolver = Resolver({"example.com": [[PUBLIC], ["127.0.0.1"]]})
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok()

    result = await fetch(
        "https://example.com/idea", resolver=resolver, transport=transport(handler)
    )
    assert resolver.calls == ["example.com"]
    assert seen[0].url.host == PUBLIC  # connected to the checked address
    assert seen[0].headers["host"] == "example.com"  # virtual host kept
    assert seen[0].extensions["sni_hostname"] == "example.com"  # TLS name kept
    assert result.url == "https://example.com/idea"


async def test_ipv6_target_and_non_default_host_header() -> None:
    resolver = Resolver({"v6.test": [["2606:4700:4700::1111"]]})
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return ok()

    await fetch("http://v6.test:443/x?q=1", resolver=resolver, transport=transport(handler))
    assert seen[0].url.host == "2606:4700:4700::1111"
    assert seen[0].url.port == 443
    assert seen[0].url.query == b"q=1"
    assert seen[0].headers["host"] == "v6.test:443"


async def test_redirect_to_private_address_is_refused() -> None:
    resolver = Resolver({"example.com": [[PUBLIC]]})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://169.254.169.254/latest/"})

    with pytest.raises(FetchError, match="private or local"):
        await fetch("http://example.com/", resolver=resolver, transport=transport(handler))


async def test_redirect_is_rechecked_by_name_each_hop() -> None:
    """A redirect back to the same name is resolved again; a rebinding answer is caught."""
    resolver = Resolver({"example.com": [[PUBLIC], ["10.0.0.7"]]})

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(301, headers={"location": "/next"})

    with pytest.raises(FetchError, match="private or local"):
        await fetch("http://example.com/", resolver=resolver, transport=transport(handler))
    assert resolver.calls == ["example.com", "example.com"]


async def test_redirect_limit_and_relative_location() -> None:
    resolver = dns(example_com=PUBLIC)
    hops: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        hops.append(request.url.path)
        if len(hops) <= 3:
            return httpx.Response(302, headers={"location": f"/hop{len(hops)}"})
        return ok()

    result = await fetch(
        "http://example.com/start", resolver=resolver, transport=transport(handler)
    )
    assert hops == ["/start", "/hop1", "/hop2", "/hop3"]
    assert result.redirects[-1] == "http://example.com/hop3"

    def forever(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "/again"})

    with pytest.raises(FetchError, match="too many times"):
        await fetch("http://example.com/", resolver=resolver, transport=transport(forever))


async def test_broken_redirect_and_error_status() -> None:
    resolver = dns(example_com=PUBLIC)
    with pytest.raises(FetchError, match="broken redirect"):
        await fetch(
            "http://example.com/",
            resolver=resolver,
            transport=transport(lambda r: httpx.Response(302)),
        )
    with pytest.raises(FetchError, match=r"error \(404\)"):
        await fetch(
            "http://example.com/",
            resolver=resolver,
            transport=transport(lambda r: httpx.Response(404)),
        )


async def test_no_cookies_or_credentials_are_sent() -> None:
    resolver = dns(example_com=PUBLIC)
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if len(seen) == 1:
            return httpx.Response(302, headers={"location": "/b", "set-cookie": "sid=abc; Path=/"})
        return ok()

    await fetch("http://example.com/a", resolver=resolver, transport=transport(handler))
    for request in seen:
        assert "cookie" not in request.headers
        assert "authorization" not in request.headers
        assert request.headers["user-agent"] == USER_AGENT
        assert request.headers["accept-encoding"] == "identity"


# ---- body rules -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    "media", ["application/octet-stream", "image/png", "application/javascript", ""]
)
async def test_only_html_text_and_pdf(media: str) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": media} if media else {}, content=b"x")

    with pytest.raises(FetchError, match="Only web pages"):
        await fetch(
            "http://example.com/", resolver=dns(example_com=PUBLIC), transport=transport(handler)
        )


async def test_oversized_body_refused_declared_and_streamed() -> None:
    policy = FetchPolicy(max_bytes=1000)
    declared = httpx.Response(
        200, headers={"content-type": "text/plain", "content-length": "5000"}, content=b"x" * 5000
    )
    with pytest.raises(FetchError, match="too large"):
        await fetch(
            "http://example.com/",
            policy,
            resolver=dns(example_com=PUBLIC),
            transport=transport(lambda r: declared),
        )

    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(100):
            yield b"y" * 100

    def streamed(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/plain"}, content=chunks())

    with pytest.raises(FetchError, match="too large"):
        await fetch(
            "http://example.com/",
            policy,
            resolver=dns(example_com=PUBLIC),
            transport=transport(streamed),
        )


async def test_slow_body_hits_the_deadline() -> None:
    async def trickle() -> AsyncIterator[bytes]:
        while True:
            await asyncio.sleep(0.05)
            yield b"."

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/plain"}, content=trickle())

    with pytest.raises(FetchError, match="too long"):
        await fetch(
            "http://example.com/",
            FetchPolicy(timeout_s=0.3),
            resolver=dns(example_com=PUBLIC),
            transport=transport(handler),
        )


async def test_compressed_body_refused() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, headers={"content-type": "text/html", "content-encoding": "gzip"}, content=b"x"
        )

    with pytest.raises(FetchError, match="compressed"):
        await fetch(
            "http://example.com/", resolver=dns(example_com=PUBLIC), transport=transport(handler)
        )


async def test_connection_error_is_friendly() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(FetchError, match="Could not connect"):
        await fetch(
            "http://example.com/", resolver=dns(example_com=PUBLIC), transport=transport(handler)
        )


async def test_happy_path_returns_body_and_type() -> None:
    result = await fetch(
        "HTTP://Example.COM/Page",
        resolver=dns(example_com=PUBLIC),
        transport=transport(lambda r: ok()),
    )
    assert result.media_type == "text/html"
    assert result.body == HTML
    assert result.url == "http://example.com/Page"


async def test_system_resolver_resolves_localhost() -> None:
    from forge.retrieval.fetch import system_resolver

    assert set(await system_resolver("localhost", 80)) & {"127.0.0.1", "::1"}


@pytest.mark.parametrize("host", ["2130706433", "0x7f000001", "017700000001", "127.1", "localhost"])
async def test_numeric_host_tricks_with_the_real_resolver(host: str) -> None:
    """Decimal, hex, octal and short forms all resolve to loopback, and are refused."""
    with pytest.raises(FetchError, match="private or local"):
        await fetch(f"http://{host}/", transport=transport(lambda r: ok()))
