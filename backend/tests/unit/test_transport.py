"""M3 P2 (AC-P2.5): the pinned transport for provider, search and renderer requests."""

from __future__ import annotations

from collections.abc import Sequence

import httpx
import pytest

from forge.core.config import Settings
from forge.gateway.errors import GatewayError
from forge.gateway.providers import make_adapters
from forge.gateway.providers.base import Connection
from forge.retrieval.transport import PinnedTransport, UnsafeAddressError

pytestmark = pytest.mark.asyncio


def resolver(*answers: Sequence[str]):  # type: ignore[no-untyped-def]
    """Returns each answer list in turn (to model DNS that changes between lookups)."""
    calls: list[str] = []
    queue = list(answers)

    async def resolve(host: str, port: int) -> Sequence[str]:
        calls.append(host)
        return queue.pop(0) if len(queue) > 1 else queue[0]

    resolve.calls = calls  # type: ignore[attr-defined]
    return resolve


class Capture(httpx.AsyncBaseTransport):
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return httpx.Response(200, json={"ok": True})


async def _get(t: httpx.AsyncBaseTransport, url: str) -> httpx.Response:
    async with httpx.AsyncClient(transport=t) as c:
        return await c.get(url)


async def test_public_address_is_pinned_with_host_and_sni() -> None:
    inner = Capture()
    t = PinnedTransport(resolver=resolver(["93.184.216.34"]), inner=inner)
    r = await _get(t, "https://api.search.example/v1/x?q=1")
    assert r.status_code == 200
    sent = inner.requests[0]
    assert sent.url.host == "93.184.216.34" and sent.url.path == "/v1/x"
    assert sent.url.params["q"] == "1"
    assert sent.headers["Host"] == "api.search.example"
    assert sent.extensions["sni_hostname"] == "api.search.example"


async def test_custom_port_keeps_port_in_host_header() -> None:
    inner = Capture()
    t = PinnedTransport(resolver=resolver(["93.184.216.34"]), inner=inner)
    await _get(t, "https://api.search.example:8443/")
    assert inner.requests[0].headers["Host"] == "api.search.example:8443"
    assert inner.requests[0].url.port == 8443


@pytest.mark.parametrize(
    "answers",
    [["127.0.0.1"], ["10.0.0.5"], ["169.254.169.254"], ["::1"], ["93.184.216.34", "10.0.0.1"]],
)
async def test_private_or_mixed_answers_are_refused(answers: list[str]) -> None:
    inner = Capture()
    t = PinnedTransport(resolver=resolver(answers), inner=inner)
    with pytest.raises(UnsafeAddressError):
        await _get(t, "https://internal.example/")
    assert inner.requests == []


async def test_rebinding_cannot_redirect_the_connection() -> None:
    """The first lookup is public; even if DNS later says 127.0.0.1, this request was already
    sent to the checked address, and the next request is checked again and refused."""
    inner = Capture()
    dns = resolver(["93.184.216.34"], ["127.0.0.1"])
    t = PinnedTransport(resolver=dns, inner=inner)
    await _get(t, "https://flip.example/")
    assert inner.requests[0].url.host == "93.184.216.34"
    with pytest.raises(UnsafeAddressError):
        await _get(t, "https://flip.example/")
    assert len(inner.requests) == 1 and dns.calls == ["flip.example", "flip.example"]  # type: ignore[attr-defined]


async def test_allowed_local_host_passes_and_http_elsewhere_refused() -> None:
    inner = Capture()
    t = PinnedTransport(["ollama"], resolver=resolver(["10.0.0.9"]), inner=inner)
    await _get(t, "http://ollama:11434/v1/models")
    assert inner.requests[0].url.host == "ollama"
    with pytest.raises(UnsafeAddressError):
        await _get(t, "http://public.example/")
    with pytest.raises(UnsafeAddressError):
        await _get(t, "https://10.1.2.3/")


async def test_model_adapter_refuses_custom_url_that_resolves_private() -> None:
    """Through the gateway's default adapters (no injected transport): a custom base URL whose
    name resolves to a private address never gets a request."""

    async def private(host: str, port: int) -> Sequence[str]:
        return ["10.20.30.40"]

    adapter = make_adapters(Settings(custom_provider_hosts=["localhost"]))["openai_compatible"]
    pinned = adapter._transport  # type: ignore[attr-defined]
    assert isinstance(pinned, PinnedTransport) and pinned.allowed_hosts == {"localhost"}
    pinned._resolver = private
    with pytest.raises(GatewayError):
        await adapter.list_models(Connection("custom", "https://evil.example/v1", "k"))
