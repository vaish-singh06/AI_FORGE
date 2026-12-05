"""Fetch one research page safely, politely and with a clear outcome (M3 P2).

For each URL: FORGE's own checks first (scheme, port, credentials, public address), then
robots.txt for that origin (fetched once per fetcher, RFC 9309), then at most ``per_domain``
parallel fetches per host, then extraction. A page is

- ``refused``: FORGE did not fetch it (private address, robots.txt, bad URL). Not stored;
- ``unavailable``: fetched, but no usable text (``js_required``, ``paywall``, ``blocked``…);
- ``ok``: clean text and metadata.

A JavaScript-only page is sent to the renderer only if one is given (owner opt-in + key).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Literal

import httpx

from forge.core.logging import get_logger
from forge.retrieval.extract import PageText, extract_research_page
from forge.retrieval.fetch import (
    REFUSALS,
    FetchError,
    FetchPolicy,
    Resolver,
    check_url,
    fetch,
    system_resolver,
)
from forge.retrieval.renderer import Renderer, RenderError
from forge.retrieval.robots import RobotsRules, from_error, origin, parse, robots_url

log = get_logger("forge.retrieval.pages")
RESEARCH_USER_AGENT = (
    "FORGE-research/0.3 (student research assistant; reads public pages; respects robots.txt)"
)
PER_DOMAIN = 4
Status = Literal["ok", "unavailable", "refused"]

_HTTP_REASONS = {401: "blocked", 403: "blocked", 429: "blocked", 402: "paywall", 451: "blocked",
                 404: "not_found", 410: "not_found"}  # fmt: skip


@dataclass(frozen=True)
class PageOutcome:
    url: str
    status: Status
    reason: str | None
    message: str
    final_url: str | None = None
    http_status: int | None = None
    page: PageText | None = None


def _unavailable_reason(exc: FetchError) -> str:
    if exc.reason == "http_error" and exc.status is not None:
        return _HTTP_REASONS.get(exc.status, "error")
    return exc.reason


class PageFetcher:
    """One per run (or per console session): holds the robots cache and per-domain limits."""

    def __init__(
        self,
        policy: FetchPolicy,
        *,
        resolver: Resolver = system_resolver,
        transport: httpx.AsyncBaseTransport | None = None,
        renderer: Renderer | None = None,
        per_domain: int = PER_DOMAIN,
        user_agent: str = RESEARCH_USER_AGENT,
    ) -> None:
        self.policy = policy
        self._resolver = resolver
        self._transport = transport
        self._renderer = renderer
        self._per_domain = per_domain
        self._ua = user_agent
        self._robots: dict[str, RobotsRules] = {}
        self._robots_locks: dict[str, asyncio.Lock] = {}
        self._domains: dict[str, asyncio.Semaphore] = {}
        self.robots_fetches = 0

    def _domain(self, url: str) -> asyncio.Semaphore:
        key = origin(url)
        if key not in self._domains:
            self._domains[key] = asyncio.Semaphore(self._per_domain)
        return self._domains[key]

    async def _get(self, url: str) -> object:
        return await fetch(
            url,
            self.policy,
            resolver=self._resolver,
            transport=self._transport,
            user_agent=self._ua,
        )

    async def rules_for(self, url: str) -> RobotsRules:
        key = origin(url)
        lock = self._robots_locks.setdefault(key, asyncio.Lock())
        async with lock:  # concurrent pages of one site read robots.txt once
            if key not in self._robots:
                self.robots_fetches += 1
                try:
                    async with self._domain(url):
                        result = await self._get(robots_url(url))
                    body = getattr(result, "body", b"")
                    self._robots[key] = parse(body.decode("utf-8", errors="replace"))
                except FetchError as exc:
                    self._robots[key] = from_error(exc)
            return self._robots[key]

    async def fetch(self, url: str) -> PageOutcome:
        try:
            await check_url(url, self.policy, self._resolver)
        except FetchError as exc:
            log.info("fetch_refused", reason=exc.reason)
            return PageOutcome(url, "refused", exc.reason, str(exc))
        rules = await self.rules_for(url)
        if not rules.allows(url):
            log.info("fetch_refused", reason="robots", note=rules.note)
            return PageOutcome(
                url, "refused", "robots", "The site's robots.txt does not allow FORGE to read it."
            )
        try:
            async with self._domain(url):
                result = await fetch(
                    url,
                    self.policy,
                    resolver=self._resolver,
                    transport=self._transport,
                    user_agent=self._ua,
                )
        except FetchError as exc:
            if exc.reason in REFUSALS:  # e.g. a redirect to a private address
                log.info("fetch_refused", reason=exc.reason)
                return PageOutcome(url, "refused", exc.reason, str(exc))
            reason = _unavailable_reason(exc)
            log.info("fetch_unavailable", reason=reason, status=exc.status)
            return PageOutcome(url, "unavailable", reason, str(exc), http_status=exc.status)
        page = await extract_research_page(result)
        if page.reason == "js_required" and self._renderer is not None:
            try:
                page = await self._renderer(result.url)
            except RenderError as exc:
                log.info("render_failed", reason=exc.reason)
                return PageOutcome(
                    url, "unavailable", "js_required",
                    f"The page needs JavaScript and the renderer failed ({exc.reason}).",
                    final_url=result.url, http_status=200,
                )  # fmt: skip
        if page.reason is not None:
            messages = {
                "js_required": "The page needs JavaScript to show its text.",
                "paywall": "The page is behind a paywall.",
                "too_short": "The page has too little readable text.",
                "no_text": "No readable text was found.",
            }
            return PageOutcome(
                url, "unavailable", page.reason, messages.get(page.reason, page.reason),
                final_url=result.url, http_status=200, page=page,
            )  # fmt: skip
        return PageOutcome(url, "ok", None, "", final_url=result.url, http_status=200, page=page)
