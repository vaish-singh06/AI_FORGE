"""Optional third-party renderer for JavaScript-only pages (ADR-014 D6).

Used only when the run's owner opted in **and** has a renderer key. The page's URL is then sent
to the renderer (Jina Reader), which is why it is off by default. The URL has already passed
FORGE's own checks (public address, robots.txt); the request goes through the pinned transport
with the same size cap and a timeout.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx

from forge.retrieval.extract import MIN_TEXT_CHARS, PageText
from forge.retrieval.text import normalise

JINA_BASE = "https://r.jina.ai/"
MAX_BYTES = 2 * 1024 * 1024
Renderer = Callable[[str], Awaitable[PageText]]


class RenderError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def jina_renderer(
    api_key: str,
    transport: httpx.AsyncBaseTransport,
    *,
    base: str = JINA_BASE,
    timeout_s: float = 20.0,
) -> Renderer:
    async def render(url: str) -> PageText:
        async with httpx.AsyncClient(
            transport=transport, trust_env=False, follow_redirects=False, timeout=timeout_s
        ) as client:
            try:
                async with client.stream(
                    "GET",
                    base + url,
                    headers={
                        "Authorization": f"Bearer {api_key}",
                        "X-Return-Format": "text",
                        "Accept": "text/plain",
                    },
                ) as response:
                    if response.status_code in (401, 403):
                        raise RenderError("renderer_auth")
                    if response.status_code != 200:
                        raise RenderError("renderer_error")
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > MAX_BYTES:
                            raise RenderError("too_large")
            except httpx.HTTPError as exc:
                raise RenderError("renderer_unreachable") from exc
        text = normalise(body.decode("utf-8", errors="replace"))
        if len(text) < MIN_TEXT_CHARS:
            raise RenderError("too_short")
        # The renderer gives no trustworthy metadata: no title guess, date unknown.
        return PageText(text, "", None, None, "unknown", "jina-reader")

    return render
