"""Safe fetcher for user-supplied links (M2 P1, ADR-013 §4; the seed of M3 retrieval).

Every hop of a fetch:
1. checks the URL: http/https only, ports 80/443, no credentials in it;
2. resolves the host **once** and refuses any non-public address;
3. connects to that checked IP (the Host header and TLS SNI keep the real name), so a DNS answer
   that changes between the check and the connection (DNS rebinding) cannot redirect us;
4. follows at most 3 redirects, re-checking each one from step 1.

The body is streamed with a hard size cap, the whole fetch has one deadline, only HTML, plain text
and PDF are accepted, and no cookies or credentials are ever sent.
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx

USER_AGENT = "FORGE-intake/0.2 (fetches links a user supplied for their own idea)"
ALLOWED_TYPES = ("text/html", "text/plain", "application/pdf")
REDIRECT_CODES = frozenset({301, 302, 303, 307, 308})
DEFAULT_PORTS = {"http": 80, "https": 443}

IP = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], Awaitable[Sequence[str]]]

# Ranges ``is_global`` does not flag on every Python version, or that embed an IPv4 address.
_EXTRA_BLOCKED = tuple(
    ipaddress.ip_network(n)
    for n in (
        "100.64.0.0/10",  # carrier-grade NAT
        "192.0.0.0/24",  # IETF protocol assignments
        "198.18.0.0/15",  # benchmarking
        "fd00:ec2::/32",  # cloud metadata over IPv6 (also ULA)
    )
)
_NAT64 = ipaddress.ip_network("64:ff9b::/96")


class FetchError(Exception):
    """A link that cannot be fetched. ``str()`` is a short message safe to show the user.

    ``reason`` is a short code for logs and stored sources; ``status`` the HTTP status if the
    server answered. Reasons in ``REFUSALS`` mean FORGE refused before sending anything.
    """

    def __init__(self, message: str, reason: str = "error", status: int | None = None) -> None:
        super().__init__(message)
        self.reason = reason
        self.status = status


#: FORGE refused the URL itself (nothing was requested from that address).
REFUSALS = frozenset({"invalid_url", "scheme", "credentials", "port", "private_address", "dns"})


@dataclass(frozen=True)
class FetchPolicy:
    max_bytes: int = 2 * 1024 * 1024
    timeout_s: float = 10.0
    max_redirects: int = 3
    #: Exact host names that skip the public-address and port rules (local mock servers in
    #: dev/test only; ignored in staging and production, see ``intake.service.fetch_policy``).
    allowed_hosts: frozenset[str] = field(default_factory=frozenset)


@dataclass(frozen=True)
class FetchResult:
    url: str  # final URL after redirects
    media_type: str
    body: bytes
    redirects: tuple[str, ...]


def is_public(ip: IP) -> bool:
    """True only for globally routable unicast addresses, after unwrapping embedded IPv4."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            return is_public(ip.ipv4_mapped)
        if ip.sixtofour is not None:
            return is_public(ip.sixtofour)
        if ip.teredo is not None:
            return False
        if ip in _NAT64:
            return is_public(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    if ip.is_multicast or not ip.is_global:
        return False
    return not any(ip in net for net in _EXTRA_BLOCKED if net.version == ip.version)


async def system_resolver(host: str, port: int) -> Sequence[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM, proto=socket.IPPROTO_TCP)
    return [str(info[4][0]) for info in infos]


@dataclass(frozen=True)
class _Target:
    scheme: str
    host: str  # lower-case name (or literal IP) from the URL
    port: int
    ip: IP
    url: str  # normalised URL with the original host

    def pinned_url(self) -> str:
        parts = urlsplit(self.url)
        literal = f"[{self.ip}]" if self.ip.version == 6 else str(self.ip)
        netloc = literal if self.port == DEFAULT_PORTS[self.scheme] else f"{literal}:{self.port}"
        return urlunsplit((self.scheme, netloc, parts.path or "/", parts.query, ""))

    def host_header(self) -> str:
        name = f"[{self.host}]" if ":" in self.host else self.host
        return name if self.port == DEFAULT_PORTS[self.scheme] else f"{name}:{self.port}"


async def resolve_checked(
    host: str, port: int, allowed_hosts: frozenset[str], resolver: Resolver
) -> IP:
    """Resolve ``host`` once; every answer must be public unless the host is allowed by name.

    Returns the address to connect to. Raises FetchError (``dns`` or ``private_address``).
    """
    try:
        literal: IP | None = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None:
        candidates: list[IP] = [literal]
    else:
        try:
            answers = await resolver(host, port)
        except (OSError, UnicodeError) as exc:
            raise FetchError(f"Could not find the website {host}.", "dns") from exc
        candidates = []
        for answer in answers:
            try:
                candidates.append(ipaddress.ip_address(answer.split("%", 1)[0]))
            except ValueError:
                continue
        if not candidates:
            raise FetchError(f"Could not find the website {host}.", "dns")
    if host not in allowed_hosts and not all(is_public(ip) for ip in candidates):
        # All answers must be public: a mixed answer is a classic rebinding trick.
        raise FetchError(
            "That link points to a private or local network address.", "private_address"
        )
    return candidates[0]


async def check_url(url: str, policy: FetchPolicy, resolver: Resolver) -> _Target:
    """Validate ``url`` and resolve it to one checked address (raises FetchError)."""
    try:
        parts = urlsplit(url.strip())
        port = parts.port
    except ValueError as exc:
        raise FetchError("That link is not a valid web address.", "invalid_url") from exc
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    if scheme not in DEFAULT_PORTS or not host:
        raise FetchError("Only http:// and https:// links can be added.", "scheme")
    if parts.username is not None or parts.password is not None:
        raise FetchError(
            "Links with a user name or password in them are not allowed.", "credentials"
        )
    port = port or DEFAULT_PORTS[scheme]
    if port not in (80, 443) and host not in policy.allowed_hosts:
        raise FetchError("Only links on the standard web ports (80 and 443) can be added.", "port")
    normalised = urlunsplit((scheme, parts.netloc.lower(), parts.path or "/", parts.query, ""))

    ip = await resolve_checked(host, port, policy.allowed_hosts, resolver)
    return _Target(scheme, host, port, ip, normalised)


async def fetch(
    url: str,
    policy: FetchPolicy | None = None,
    *,
    resolver: Resolver = system_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
    user_agent: str = USER_AGENT,
) -> FetchResult:
    """Fetch ``url`` safely. Raises FetchError with a user-facing message on any refusal."""
    policy = policy or FetchPolicy()
    try:
        async with asyncio.timeout(policy.timeout_s):
            return await _fetch(url, policy, resolver, transport, user_agent)
    except TimeoutError as exc:
        raise FetchError("The website took too long to respond.", "timeout") from exc


async def _fetch(
    url: str,
    policy: FetchPolicy,
    resolver: Resolver,
    transport: httpx.AsyncBaseTransport | None,
    user_agent: str,
) -> FetchResult:
    redirects: list[str] = []
    current = url
    for _hop in range(policy.max_redirects + 1):
        target = await check_url(current, policy, resolver)
        # A new client per hop: no cookie jar survives from one response to the next request.
        async with httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            trust_env=False,  # never pick up proxy settings or .netrc credentials
            timeout=httpx.Timeout(policy.timeout_s),
        ) as client:
            request = client.build_request(
                "GET",
                target.pinned_url(),
                headers={
                    "Host": target.host_header(),
                    "User-Agent": user_agent,
                    "Accept": "text/html, text/plain;q=0.9, application/pdf;q=0.8",
                    "Accept-Encoding": "identity",  # no decompression bombs
                },
                extensions={"sni_hostname": target.host} if target.scheme == "https" else {},
            )
            try:
                response = await client.send(request, stream=True)
            except httpx.HTTPError as exc:
                raise FetchError("Could not connect to the website.", "connect") from exc
            try:
                if response.status_code in REDIRECT_CODES:
                    location = response.headers.get("location")
                    if not location:
                        raise FetchError("The website sent a broken redirect.", "redirect")
                    current = urljoin(target.url, location)
                    redirects.append(current)
                    continue
                if response.status_code != 200:
                    raise FetchError(
                        f"The website answered with an error ({response.status_code}).",
                        "http_error",
                        response.status_code,
                    )
                media_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if media_type not in ALLOWED_TYPES:
                    raise FetchError(
                        "Only web pages, plain text and PDF links can be added"
                        f" (this link is {media_type or 'an unknown type'}).",
                        "media_type",
                        200,
                    )
                encoding = response.headers.get("content-encoding", "identity").strip().lower()
                if encoding not in {"", "identity"}:
                    # We asked for identity; a compressed body could be a decompression bomb.
                    raise FetchError(
                        "The website sent a compressed page FORGE cannot accept.", "compressed", 200
                    )
                declared = response.headers.get("content-length", "")
                if declared.isdigit() and int(declared) > policy.max_bytes:
                    raise FetchError("That page is too large (over 2 MB).", "too_large", 200)
                body = bytearray()
                async for chunk in response.aiter_bytes():  # no decoding: identity only
                    body.extend(chunk)
                    if len(body) > policy.max_bytes:
                        raise FetchError("That page is too large (over 2 MB).", "too_large", 200)
                return FetchResult(target.url, media_type, bytes(body), tuple(redirects))
            finally:
                await response.aclose()
    raise FetchError("The link redirects too many times.", "redirects")
