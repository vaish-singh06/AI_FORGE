"""An httpx transport that only connects to checked addresses (M3 P2, ADR-014 D18).

Used for every outbound API call FORGE makes on a user's behalf: model providers (including the
custom base URLs of ADR-012), search providers and the page renderer. For each request it
resolves the host **once**, refuses any non-public answer (unless the host is allowed by exact
name, e.g. a local Ollama), and connects to that checked IP while keeping the real name for the
``Host`` header and TLS (SNI and certificate check). A DNS answer that changes between the check
and the connection (rebinding) therefore cannot reach an internal address.

This closes the M2 accepted risk on provider base URLs (threat T13).
"""

from __future__ import annotations

from collections.abc import Iterable

import httpx

from forge.retrieval.fetch import (
    DEFAULT_PORTS,
    FetchError,
    Resolver,
    resolve_checked,
    system_resolver,
)


class UnsafeAddressError(httpx.ConnectError):
    """Raised instead of connecting; an ``httpx.TransportError`` so callers treat it as a
    failed connection."""


class PinnedTransport(httpx.AsyncBaseTransport):
    def __init__(
        self,
        allowed_hosts: Iterable[str] = (),
        *,
        resolver: Resolver = system_resolver,
        inner: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.allowed_hosts = frozenset(h.lower() for h in allowed_hosts)
        self._resolver = resolver
        self._inner = inner or httpx.AsyncHTTPTransport(retries=0)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        scheme = url.scheme
        host = url.host.lower().rstrip(".")
        if scheme not in DEFAULT_PORTS or not host:
            raise UnsafeAddressError("only http(s) URLs are allowed", request=request)
        port = url.port or DEFAULT_PORTS[scheme]
        if host in self.allowed_hosts:
            return await self._inner.handle_async_request(request)
        if scheme != "https":
            raise UnsafeAddressError(
                f"{host}: plain http is only allowed for local hosts", request=request
            )
        try:
            ip = await resolve_checked(host, port, self.allowed_hosts, self._resolver)
        except FetchError as exc:
            raise UnsafeAddressError(f"{host}: {exc.reason}", request=request) from exc
        headers = httpx.Headers(request.headers)
        headers["Host"] = host if port == DEFAULT_PORTS[scheme] else f"{host}:{port}"
        extensions = dict(request.extensions)
        extensions["sni_hostname"] = host
        pinned = httpx.Request(
            request.method,
            url.copy_with(host=str(ip)),
            headers=headers,
            stream=request.stream,
            extensions=extensions,
        )
        return await self._inner.handle_async_request(pinned)

    async def aclose(self) -> None:
        await self._inner.aclose()
