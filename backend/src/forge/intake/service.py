"""Adding, listing and removing a run's inputs (M2 P1). Runs inside the caller's transaction.

Inputs can change only while the run is a Draft. Each add re-checks the per-kind limit with the run
row locked, so two concurrent requests cannot both take the last slot. Slow work (fetching a link,
parsing a PDF) happens *before* the lock is taken.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from forge.core.config import Settings
from forge.intake.inputs import (
    FILE_MAX_BYTES,
    FILE_TYPES,
    MAX_FILES,
    MAX_LINKS,
    STORED_TEXT_MAX_CHARS,
    TEXT_MAX_CHARS,
    TEXT_MIN_CHARS,
    TOKEN_CAP,
    Share,
    apportion,
    display_name,
    file_extension,
)
from forge.intake.pdf import PdfError, extract_pdf_text
from forge.intake.text import InputRefusedError, decode_text, normalise
from forge.models import Run, RunInput
from forge.pipeline.events import emit
from forge.pipeline.states import RunState
from forge.retrieval.extract import extract_text
from forge.retrieval.fetch import FetchError, FetchPolicy, Resolver, fetch, system_resolver

LIMITS = {"link": MAX_LINKS, "file": MAX_FILES, "text": 1}


class InputStateError(Exception):
    """Inputs can only change while the run is a Draft (HTTP 409)."""


class DuplicateInputError(Exception):
    """The same content is already an input of this run (HTTP 409)."""


def fetch_policy(settings: Settings) -> FetchPolicy:
    allowed = (
        frozenset() if settings.is_production_like else frozenset(settings.fetch_allowed_hosts)
    )
    return FetchPolicy(timeout_s=settings.fetch_timeout_s, allowed_hosts=allowed)


def _sha256(data: bytes | str) -> str:
    raw = data.encode() if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def _require_draft(run: Run) -> None:
    if run.state != RunState.DRAFT.value:
        raise InputStateError("Inputs can only be changed before the run starts.")


async def _count(db: AsyncSession, run_id: uuid.UUID, kind: str) -> int:
    return (
        await db.scalar(
            select(func.count())
            .select_from(RunInput)
            .where(RunInput.run_id == run_id, RunInput.kind == kind)
        )
        or 0
    )


async def _precheck(db: AsyncSession, run: Run, kind: str) -> None:
    """Cheap checks before slow work; repeated under the lock in ``_store``."""
    _require_draft(run)
    if await _count(db, run.id, kind) >= LIMITS[kind]:
        raise InputRefusedError(_limit_message(kind))


def _limit_message(kind: str) -> str:
    return {
        "link": f"You can add up to {MAX_LINKS} links.",
        "file": f"You can add up to {MAX_FILES} files.",
        "text": "This run already has its idea text.",
    }[kind]


async def _store(db: AsyncSession, run_id: uuid.UUID, row: RunInput) -> RunInput:
    run = await db.get(Run, run_id, with_for_update=True, populate_existing=True)
    if run is None:  # pragma: no cover - the caller already loaded it
        raise InputStateError("Run not found.")
    _require_draft(run)
    if await _count(db, run_id, row.kind) >= LIMITS[row.kind]:
        raise InputRefusedError(_limit_message(row.kind))
    duplicate = await db.scalar(
        select(RunInput.id).where(RunInput.run_id == run_id, RunInput.sha256 == row.sha256)
    )
    if duplicate is not None:
        raise DuplicateInputError("That input has already been added to this run.")
    db.add(row)
    await db.flush()
    await rebalance(db, run_id)
    await emit(
        db,
        run_id,
        "input_added",
        stage=RunState.DRAFT.value,
        message=f"Added {row.kind}: {row.name}",
        data={"input_id": str(row.id), "kind": row.kind},
    )
    return row


# ---- add -------------------------------------------------------------------------------------
async def add_text(db: AsyncSession, run: Run, text: str) -> RunInput:
    clean = normalise(text)
    if not TEXT_MIN_CHARS <= len(clean) <= TEXT_MAX_CHARS:
        raise InputRefusedError(
            f"Describe the idea in {TEXT_MIN_CHARS} to {TEXT_MAX_CHARS:,} characters."
        )
    _require_draft(run)
    row = RunInput(
        run_id=run.id,
        kind="text",
        name="Idea description",
        media_type="text/plain",
        size_bytes=len(clean.encode()),
        sha256=_sha256(clean),
        text=clean,
    )
    return await _store(db, run.id, row)


async def add_link(
    db: AsyncSession,
    run: Run,
    url: str,
    settings: Settings,
    *,
    resolver: Resolver = system_resolver,
    transport: httpx.AsyncBaseTransport | None = None,
) -> RunInput:
    await _precheck(db, run, "link")
    try:
        result = await fetch(url, fetch_policy(settings), resolver=resolver, transport=transport)
        extracted = await extract_text(result)
    except FetchError as exc:
        raise InputRefusedError(str(exc)) from exc
    text = normalise(extracted.text)[:STORED_TEXT_MAX_CHARS]
    if not text:
        raise InputRefusedError("No readable text was found at that link.")
    row = RunInput(
        run_id=run.id,
        kind="link",
        name=(extracted.title or result.url)[:200],
        url=result.url[:2000],
        media_type=result.media_type,
        size_bytes=len(result.body),
        sha256=_sha256(result.url),  # the same page twice is a duplicate, even if it changed
        text=text,
    )
    return await _store(db, run.id, row)


async def add_file(db: AsyncSession, run: Run, filename: str | None, data: bytes) -> RunInput:
    await _precheck(db, run, "file")
    name = display_name(filename)
    ext = file_extension(name)
    if ext not in FILE_TYPES:
        raise InputRefusedError("Only .pdf, .md and .txt files can be added.")
    if len(data) > FILE_MAX_BYTES:
        raise InputRefusedError("Files can be at most 10 MB.")
    if not data:
        raise InputRefusedError("That file is empty.")
    if ext == ".pdf":
        try:
            text = (await extract_pdf_text(data)).text
        except PdfError as exc:
            raise InputRefusedError(str(exc)) from exc
    else:
        text = decode_text(data)
        if not text:
            raise InputRefusedError("That file has no text in it.")
    row = RunInput(
        run_id=run.id,
        kind="file",
        name=name,
        media_type=FILE_TYPES[ext],
        size_bytes=len(data),
        sha256=_sha256(data),
        text=text[:STORED_TEXT_MAX_CHARS],
    )
    return await _store(db, run.id, row)


# ---- list / remove / budget ------------------------------------------------------------------
async def list_inputs(db: AsyncSession, run_id: uuid.UUID) -> list[RunInput]:
    rows = await db.scalars(
        select(RunInput).where(RunInput.run_id == run_id).order_by(RunInput.created_at, RunInput.id)
    )
    return list(rows)


@dataclass(frozen=True)
class Budget:
    limit_tokens: int
    used_tokens: int
    shares: dict[uuid.UUID, Share]


async def budget(db: AsyncSession, run_id: uuid.UUID) -> Budget:
    rows = [r for r in await list_inputs(db, run_id) if r.status == "ready"]
    shares = apportion(rows)
    return Budget(
        limit_tokens=TOKEN_CAP,
        used_tokens=sum(s.included_tokens for s in shares),
        shares={row.id: share for row, share in zip(rows, shares, strict=True)},
    )


async def rebalance(db: AsyncSession, run_id: uuid.UUID) -> Budget:
    """Recompute the token cap and store each input's ``truncated`` flag."""
    result = await budget(db, run_id)
    for row in await list_inputs(db, run_id):
        share = result.shares.get(row.id)
        row.truncated = bool(share and share.truncated)
    await db.flush()
    return result


async def remove_input(db: AsyncSession, run: Run, input_id: uuid.UUID) -> None:
    locked = await db.get(Run, run.id, with_for_update=True, populate_existing=True)
    if locked is None:  # pragma: no cover - the caller already loaded it
        raise LookupError("run not found")
    _require_draft(locked)
    row = await db.get(RunInput, input_id)
    if row is None or row.run_id != run.id:
        raise LookupError("input not found")
    if row.kind == "text":
        raise InputRefusedError("The idea text cannot be removed; edit the project instead.")
    await db.delete(row)
    await db.flush()
    await rebalance(db, run.id)
