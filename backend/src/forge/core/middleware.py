"""HTTP middleware: request IDs, security headers, body size limit, access log.

Written as pure ASGI middleware (not BaseHTTPMiddleware) so it is cheap and
works with streaming responses.
"""

import re
import time
import uuid
from typing import Any

import structlog
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from forge.core.logging import get_logger

REQUEST_ID_HEADER = "x-request-id"
API_CSP = "default-src 'none'; frame-ancestors 'none'"


def _valid_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except ValueError:
        return False
    return True


class RequestContextMiddleware:
    """Assigns a request ID, echoes it back, and writes one access-log line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.log = get_logger("forge.access")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(REQUEST_ID_HEADER.encode(), b"").decode("latin-1")
        request_id = incoming if _valid_uuid(incoming) else str(uuid.uuid4())
        scope.setdefault("state", {})["request_id"] = request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        start = time.perf_counter()
        status = 500

        async def send_wrapper(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message).append(REQUEST_ID_HEADER, request_id)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            self.log.info(
                "request",
                method=scope["method"],
                path=scope["path"],
                status=status,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
            )


class SecurityHeadersMiddleware:
    """Adds defensive headers to every HTTP response."""

    def __init__(self, app: ASGIApp, *, hsts: bool, docs_paths: frozenset[str]) -> None:
        self.app = app
        self.hsts = hsts
        self.docs_paths = docs_paths

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        is_docs = scope["path"] in self.docs_paths

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Content-Type-Options"] = "nosniff"
                headers["X-Frame-Options"] = "DENY"
                headers["Referrer-Policy"] = "no-referrer"
                headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
                headers["Cross-Origin-Opener-Policy"] = "same-origin"
                headers["Cross-Origin-Resource-Policy"] = "same-origin"
                headers["Cache-Control"] = headers.get("Cache-Control", "no-store")
                if not is_docs:  # Swagger UI needs scripts; it is disabled in production anyway
                    headers["Content-Security-Policy"] = API_CSP
                if self.hsts:
                    headers["Strict-Transport-Security"] = "max-age=63072000; includeSubDomains"
            await send(message)

        await self.app(scope, receive, send_wrapper)


class BodySizeLimitMiddleware:
    """Rejects request bodies larger than `max_bytes` with 413, without reading them fully.

    ``overrides`` raises the limit for specific paths only (pattern, max bytes), e.g. uploads.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        max_bytes: int,
        overrides: tuple[tuple[re.Pattern[str], int], ...] = (),
    ) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.overrides = overrides

    def _limit_for(self, scope: Scope) -> int:
        path = scope.get("path", "")
        for pattern, limit in self.overrides:
            if scope.get("method") == "POST" and pattern.fullmatch(path):
                return limit
        return self.max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        max_bytes = self._limit_for(scope)

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > max_bytes:
            await _send_413(scope, send)
            return

        # Streamed/chunked bodies: count bytes as they arrive. When the limit is crossed we
        # answer 413 ourselves, tell the app the client went away, and drop anything the
        # app tries to send afterwards (FastAPI would otherwise turn it into a 400).
        received = 0
        responded = False

        async def limited_receive() -> Message:
            nonlocal received, responded
            if responded:
                return {"type": "http.disconnect"}
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > max_bytes:
                    responded = True
                    await _send_413(scope, send)
                    return {"type": "http.disconnect"}
            return message

        async def guarded_send(message: Message) -> None:
            if not responded:
                await send(message)

        await self.app(scope, limited_receive, guarded_send)


class CatchAllErrorsMiddleware:
    """Innermost safety net: turns any unhandled exception into a problem-details 500.

    Starlette's own handler for `Exception` runs outside all user middleware, so its
    responses would miss the request ID and security headers. This one runs inside them.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self.log = get_logger("forge.errors")

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_wrapper(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            self.log.error("unhandled_exception", path=scope["path"], exc_info=exc)
            if started:  # too late to change the response; the connection just ends
                raise
            await _send_problem(scope, send, 500, "Internal server error", "Something went wrong.")


async def _send_413(scope: Scope, send: Send) -> None:
    await _send_problem(
        scope, send, 413, "Payload too large", "Request body exceeds the allowed size."
    )


async def _send_problem(scope: Scope, send: Send, status: int, title: str, detail: str) -> None:
    from forge.core.errors import PROBLEM_JSON, problem_body

    body = problem_body(status, title, detail, scope)
    headers: list[Any] = [
        (b"content-type", PROBLEM_JSON.encode()),
        (b"content-length", str(len(body)).encode()),
    ]
    await send({"type": "http.response.start", "status": status, "headers": headers})
    await send({"type": "http.response.body", "body": body})
