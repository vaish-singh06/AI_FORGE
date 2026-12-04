"""Login throttling by account and by client IP, stored in Postgres (no Redis needed).

After ``login_max_failures`` failures inside the window, each further attempt must wait
30 s, 60 s, 120 s … up to ``login_max_lockout_seconds`` after the most recent failure.
"""

from __future__ import annotations

import math
from datetime import timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.auth.sessions import now
from forge.core.config import Settings
from forge.models import LoginAttempt

BASE_LOCKOUT_SECONDS = 30


def email_key(email: str) -> str:
    return email.strip().lower()[:254]


def lockout_seconds(failures: int, settings: Settings) -> int:
    over = failures - settings.login_max_failures
    if over < 0:
        return 0
    return int(min(BASE_LOCKOUT_SECONDS * 2**over, settings.login_max_lockout_seconds))


async def retry_after(db: AsyncSession, email: str, ip: str, settings: Settings) -> int:
    """Seconds the caller must still wait, 0 if a login attempt is allowed now."""
    window_start = now() - timedelta(minutes=settings.login_window_minutes)
    worst = 0
    for column, value in ((LoginAttempt.email_key, email_key(email)), (LoginAttempt.ip, ip)):
        count, last = (
            await db.execute(
                select(func.count(), func.max(LoginAttempt.attempted_at)).where(
                    column == value, LoginAttempt.attempted_at > window_start
                )
            )
        ).one()
        wait = lockout_seconds(count, settings)
        if wait and last is not None:
            remaining = (last + timedelta(seconds=wait) - now()).total_seconds()
            worst = max(worst, math.ceil(remaining))
    return max(worst, 0)


async def record_failure(db: AsyncSession, email: str, ip: str) -> None:
    db.add(LoginAttempt(email_key=email_key(email), ip=ip))
    await db.flush()


async def clear_failures(db: AsyncSession, email: str) -> None:
    await db.execute(delete(LoginAttempt).where(LoginAttempt.email_key == email_key(email)))
