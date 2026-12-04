"""FastAPI dependencies for authentication and authorisation."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, TypeVar

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from forge.api.deps import DB, AppSettings
from forge.auth.csrf import require_csrf
from forge.auth.sessions import SESSION_COOKIE, resolve_session
from forge.models import Project, Run, User

T = TypeVar("T")


async def current_user(request: Request, db: DB, settings: AppSettings) -> User:
    resolved = await resolve_session(db, request.cookies.get(SESSION_COOKIE), settings)
    if resolved is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in required.")
    _, user = resolved
    request.state.user_id = str(user.id)
    return user


CurrentUser = Annotated[User, Depends(current_user)]
CSRFProtected = Depends(require_csrf)

NOT_FOUND = "Not found."


async def owned_project(db: AsyncSession, project_id: uuid.UUID, user: User) -> Project:
    """The user's project, or 404 — never 403, so other users' IDs are not confirmed to exist."""
    project = await db.get(Project, project_id)
    if project is None or project.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return project


async def owned_run(
    db: AsyncSession, run_id: uuid.UUID, user: User, *, for_update: bool = False
) -> Run:
    options: dict[str, Any] = {"with_for_update": True} if for_update else {}
    run = await db.get(Run, run_id, **options)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    project = await db.get(Project, run.project_id)
    if project is None or project.owner_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
    return run
