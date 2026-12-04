"""Job queue on Postgres: claim with FOR UPDATE SKIP LOCKED, heartbeat, stale recovery."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge.models import Job
from forge.pipeline.events import emit
from forge.pipeline.service import utcnow


@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    run_id: uuid.UUID
    stage: str
    attempts: int
    max_attempts: int


async def claim_next(db: AsyncSession, worker_id: str) -> ClaimedJob | None:
    """Take the oldest runnable job. Concurrent workers skip rows another worker holds."""
    job = await db.scalar(
        select(Job)
        .where(Job.status == "queued", Job.run_after <= text("now()"))
        .order_by(Job.run_after, Job.created_at)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.attempts += 1
    job.locked_at = utcnow()
    job.locked_by = worker_id[:100]
    await db.flush()
    return ClaimedJob(job.id, job.run_id, job.stage, job.attempts, job.max_attempts)


async def heartbeat(db: AsyncSession, job_id: uuid.UUID, worker_id: str) -> None:
    await db.execute(
        update(Job)
        .where(Job.id == job_id, Job.status == "running", Job.locked_by == worker_id)
        .values(locked_at=utcnow())
    )


async def release_stale(db: AsyncSession, older_than: timedelta) -> list[uuid.UUID]:
    """Put jobs whose worker died (no heartbeat) back in the queue. Returns their run IDs."""
    cutoff = utcnow() - older_than
    stale = (
        await db.scalars(
            select(Job)
            .where(Job.status == "running", Job.locked_at < cutoff)
            .with_for_update(skip_locked=True)
        )
    ).all()
    for job in stale:
        job.status = "queued"
        job.locked_at = None
        job.locked_by = None
        job.run_after = utcnow()
        await emit(
            db,
            job.run_id,
            "resumed",
            stage=job.stage,
            message=f"Worker lost during {job.stage}; resuming from the last finished stage",
        )
    return [job.run_id for job in stale]
