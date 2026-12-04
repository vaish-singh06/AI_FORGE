"""Server-side sessions. The cookie holds a random token; the database holds its SHA-256."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge.core.config import Settings
from forge.models import Session, User

SESSION_COOKIE = "forge_session"
TOUCH_INTERVAL = timedelta(minutes=5)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def now() -> datetime:
    return datetime.now(UTC)


async def create_session(
    db: AsyncSession, user: User, settings: Settings, user_agent: str | None
) -> str:
    token = secrets.token_urlsafe(32)  # 256 bits
    db.add(
        Session(
            user_id=user.id,
            token_hash=_hash(token),
            expires_at=now() + timedelta(days=settings.session_absolute_days),
            user_agent=(user_agent or "")[:300] or None,
        )
    )
    await db.flush()
    return token


async def resolve_session(
    db: AsyncSession, token: str | None, settings: Settings
) -> tuple[Session, User] | None:
    """Return the live session and its active user, or None. Refreshes last_seen_at."""
    if not token or len(token) > 100:
        return None
    current = now()
    idle_cutoff = current - timedelta(hours=settings.session_idle_hours)
    row = (
        await db.execute(
            select(Session, User)
            .join(User, User.id == Session.user_id)
            .where(
                Session.token_hash == _hash(token),
                Session.revoked_at.is_(None),
                Session.expires_at > current,
                Session.last_seen_at > idle_cutoff,
                User.is_active.is_(True),
            )
        )
    ).one_or_none()
    if row is None:
        return None
    session, user = row
    if current - session.last_seen_at > TOUCH_INTERVAL:
        session.last_seen_at = current
    return session, user


async def revoke_session(db: AsyncSession, token: str | None) -> None:
    if token:
        await db.execute(
            update(Session)
            .where(Session.token_hash == _hash(token), Session.revoked_at.is_(None))
            .values(revoked_at=now())
        )


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(Session)
        .where(Session.user_id == user_id, Session.revoked_at.is_(None))
        .values(revoked_at=now())
    )
