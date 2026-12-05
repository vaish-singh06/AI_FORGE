"""Base-URL checks for user-supplied provider endpoints (SSRF guard, ADR-012 §2)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlsplit

from forge.gateway.errors import GatewayError


class UnsafeURLError(GatewayError):
    pass


def check_base_url(url: str, allowed_hosts: list[str]) -> str:
    """Return the normalised URL or raise. Allowed hosts may use http; others need https and a
    public address. (Resolution happens again at request time; DNS rebinding is an accepted M1
    risk, closed by the M3 fetcher work.)"""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if parts.scheme not in {"http", "https"} or not host:
        raise UnsafeURLError("base URL must be an absolute http(s) URL")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise UnsafeURLError("base URL must not contain credentials, a query or a fragment")
    if host in {h.lower() for h in allowed_hosts}:
        return url.strip().rstrip("/")
    if parts.scheme != "https":
        raise UnsafeURLError(f"{host} is not an allowed local host; use https")
    try:
        infos = socket.getaddrinfo(host, parts.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise UnsafeURLError(f"cannot resolve {host}") from exc
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise UnsafeURLError(f"{host} resolves to a non-public address")
    return url.strip().rstrip("/")
