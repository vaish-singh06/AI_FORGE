"""Sign-in, sign-out and the current user (ADR-010). There is no public sign-up in M1."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import EmailStr, Field
from sqlalchemy import func, select

from forge.api.deps import DB, AppSettings
from forge.api.schemas import RequestModel, ResponseModel
from forge.auth import csrf, throttle
from forge.auth.deps import CSRFProtected, CurrentUser
from forge.auth.passwords import MAX_LENGTH, hash_password, needs_rehash, verify_password
from forge.auth.sessions import SESSION_COOKIE, create_session, now, revoke_session
from forge.core.config import Settings
from forge.core.errors import problem_response
from forge.core.logging import get_logger
from forge.models import User

router = APIRouter(prefix="/auth", tags=["auth"])
log = get_logger("forge.auth")

INVALID_LOGIN = "Invalid email or password."


class LoginRequest(RequestModel):
    email: Annotated[EmailStr, Field(max_length=254)]
    password: Annotated[str, Field(min_length=1, max_length=MAX_LENGTH)]


class UserOut(ResponseModel):
    id: uuid.UUID
    email: str
    display_name: str
    is_admin: bool


class CsrfOut(ResponseModel):
    csrf_token: str


def _client_ip(request: Request) -> str:
    # Behind Nginx, uvicorn's --proxy-headers sets request.client from X-Forwarded-For
    # only for trusted proxies (FORWARDED_ALLOW_IPS), so this cannot be spoofed by clients.
    return (request.client.host if request.client else "unknown")[:45]


def _set_session_cookies(response: Response, token: str, settings: Settings) -> None:
    max_age = settings.session_absolute_days * 86400
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=max_age,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )
    _set_csrf_cookie(response, csrf.new_token(), settings)


def _set_csrf_cookie(response: Response, token: str, settings: Settings) -> None:
    # Readable by the SPA on purpose (double-submit); it is not a credential on its own.
    response.set_cookie(
        csrf.CSRF_COOKIE,
        token,
        httponly=False,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.get("/csrf", response_model=CsrfOut, operation_id="getCsrfToken")
async def get_csrf(request: Request, response: Response, settings: AppSettings) -> CsrfOut:
    """Issue (or repeat) the CSRF token. Call once before the first unsafe request."""
    token = request.cookies.get(csrf.CSRF_COOKIE) or csrf.new_token()
    _set_csrf_cookie(response, token, settings)
    return CsrfOut(csrf_token=token)


@router.post(
    "/login",
    response_model=UserOut,
    dependencies=[CSRFProtected],
    responses={401: {}, 429: {}},
    operation_id="login",
)
async def login(
    body: LoginRequest, request: Request, response: Response, db: DB, settings: AppSettings
) -> UserOut | JSONResponse:
    ip = _client_ip(request)
    wait = await throttle.retry_after(db, body.email, ip, settings)
    if wait:
        log.warning("login_throttled", retry_after=wait)
        return problem_response(
            request,
            429,
            "Too many requests",
            "Too many failed sign-in attempts. Try again later.",
            {"Retry-After": str(wait)},
        )

    user = await db.scalar(select(User).where(func.lower(User.email) == body.email.lower()))
    valid = verify_password(user.password_hash if user else None, body.password)
    if not valid or user is None or not user.is_active:
        await throttle.record_failure(db, body.email, ip)
        log.info("login_failed")
        return problem_response(request, 401, "Unauthorized", INVALID_LOGIN)

    await throttle.clear_failures(db, body.email)
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)
    # Rotate: any session presented with this request is ended; a fresh one is issued.
    await revoke_session(db, request.cookies.get(SESSION_COOKIE))
    token = await create_session(db, user, settings, request.headers.get("user-agent"))
    user.last_login_at = now()
    _set_session_cookies(response, token, settings)
    log.info("login_ok", user_id=str(user.id))
    return UserOut.model_validate(user)


@router.post("/logout", status_code=204, dependencies=[CSRFProtected], operation_id="logout")
async def logout(request: Request, db: DB, settings: AppSettings) -> Response:
    await revoke_session(db, request.cookies.get(SESSION_COOKIE))
    response = Response(status_code=204)
    response.delete_cookie(
        SESSION_COOKIE, path="/", secure=settings.cookie_secure, httponly=True, samesite="lax"
    )
    return response


@router.get("/me", response_model=UserOut, responses={401: {}}, operation_id="getMe")
async def me(user: CurrentUser) -> UserOut:
    return UserOut.model_validate(user)
