"""Append-only run events (streamed to the browser over SSE)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from forge.models import RunEvent


async def emit(
    db: AsyncSession,
    run_id: uuid.UUID,
    type_: str,
    *,
    stage: str | None = None,
    message: str = "",
    data: dict[str, Any] | None = None,
) -> RunEvent:
    event = RunEvent(run_id=run_id, type=type_, stage=stage, message=message[:500], data=data or {})
    db.add(event)
    await db.flush()
    return event
