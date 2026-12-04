"""One error format for every failure: RFC 9457 problem details.

Unhandled exceptions are turned into a generic 500 by CatchAllErrorsMiddleware
(core/middleware.py); the stack trace goes to the logs only.
"""

import json
from collections.abc import Mapping
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import Scope

PROBLEM_JSON = "application/problem+json"


def _request_id(scope: Scope) -> str | None:
    state = scope.get("state") or {}
    value = state.get("request_id")
    return str(value) if value else None


def problem(status: int, title: str, detail: str, scope: Scope, **extra: Any) -> dict[str, Any]:
    return {
        "type": "about:blank",
        "title": title,
        "status": status,
        "detail": detail,
        "request_id": _request_id(scope),
        **extra,
    }


def problem_body(status: int, title: str, detail: str, scope: Scope) -> bytes:
    return json.dumps(problem(status, title, detail, scope)).encode()


def _response(payload: dict[str, Any], headers: Mapping[str, str] | None = None) -> JSONResponse:
    return JSONResponse(
        payload, status_code=payload["status"], media_type=PROBLEM_JSON, headers=headers
    )


def problem_response(
    request: Request,
    status: int,
    title: str,
    detail: str,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """A problem-details response returned (not raised), so the request's DB work still commits."""
    return _response(problem(status, title, detail, request.scope), headers)


async def http_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # handler is only registered for this type
        raise TypeError(type(exc).__name__)
    title = {
        401: "Unauthorized",
        403: "Forbidden",
        404: "Not found",
        405: "Method not allowed",
        409: "Conflict",
        429: "Too many requests",
    }.get(exc.status_code, "Request error")
    detail = exc.detail if isinstance(exc.detail, str) else title
    return _response(problem(exc.status_code, title, detail, request.scope), exc.headers)


async def validation_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # handler is only registered for this type
        raise TypeError(type(exc).__name__)
    # Return field locations and messages only, never the submitted values.
    errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
    payload = problem(422, "Validation error", "The request is invalid.", request.scope)
    payload["errors"] = errors
    return _response(payload)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(StarletteHTTPException, http_exception_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)
