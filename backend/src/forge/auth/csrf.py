"""CSRF protection: double-submit cookie + header, plus an Origin check (ADR-010)."""

from __future__ import annotations

import secrets

from fastapi import HTTPException, Request, status

CSRF_COOKIE = "forge_csrf"
CSRF_HEADER = "X-CSRF-Token"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def new_token() -> str:
    return secrets.token_urlsafe(32)


def _origin_allowed(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True  # non-browser clients; the token check still applies
    allowed: list[str] = request.app.state.settings.cors_allowed_origins
    same_origin = f"{request.url.scheme}://{request.url.netloc}"
    return origin in allowed or origin == same_origin


async def require_csrf(request: Request) -> None:
    """Dependency for every state-changing endpoint."""
    if request.method in SAFE_METHODS:
        return
    cookie = request.cookies.get(CSRF_COOKIE, "")
    header = request.headers.get(CSRF_HEADER, "")
    if not cookie or not header or not secrets.compare_digest(cookie, header):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token.")
    if not _origin_allowed(request):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-origin request refused.")
