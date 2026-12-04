"""M1 P8 real-call smoke test (TC-M1.4, TC-M1.5, AC-P8.1).

Run from the repo root once ANTHROPIC_API_KEY is set in .env:

    cd backend && uv run --env-file ../.env python ../scripts/smoke_llm.py

1. One real call to the ``smoke`` agent in ``record`` mode; prints the ``llm_calls`` row.
2. The same request in ``replay`` mode with outbound sockets blocked: output must match.
3. A run capped at US$0.01: the next call is refused before any request (run budget).

Spend: one short call, well under US$0.05. Writes one fixture to backend/fixtures/llm/.
"""

from __future__ import annotations

import asyncio
import secrets
import socket
import sys
from decimal import Decimal
from typing import Any, NoReturn

from sqlalchemy import select

from forge.core.config import LLMMode, get_settings
from forge.db.session import create_engine, create_session_factory
from forge.gateway.client import Gateway
from forge.gateway.errors import BudgetExceededError
from forge.models import LLMCall, Project, User
from forge.pipeline import service

MESSAGES = [{"role": "user", "content": "In one sentence: what is a hostel mess bill?"}]


class _NoNetworkClient:
    """Stands in for the SDK client: any use means a request would have been sent."""

    def __getattr__(self, name: str) -> NoReturn:
        raise AssertionError(f"budget check let a request through ({name})")


def _block_network() -> None:
    def refuse(*_a: Any, **_k: Any) -> NoReturn:
        raise OSError("network disabled for replay check")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.create_connection = refuse


async def main() -> int:
    base = get_settings()
    if not (base.anthropic_api_key and base.anthropic_api_key.get_secret_value()):
        print("ANTHROPIC_API_KEY is not set; nothing to do.", file=sys.stderr)
        return 2
    engine = create_engine(base)
    sf = create_session_factory(engine)
    try:
        # 1. Real call, recorded.
        record = base.model_copy(update={"llm_mode": LLMMode.RECORD})
        live = await Gateway(sf, record).call("smoke", MESSAGES)
        async with sf() as db:
            row = await db.scalar(select(LLMCall).where(LLMCall.id == live.call_id))
        if row is None:
            raise RuntimeError("llm_calls row missing")
        print(
            "1. record:",
            {
                "model": row.model,
                "prompt_version": row.prompt_version,
                "outcome": row.outcome,
                "stop_reason": row.stop_reason,
                "input_tokens": row.input_tokens,
                "output_tokens": row.output_tokens,
                "cost_usd": str(row.cost_usd),
                "latency_ms": row.latency_ms,
                "attempts": row.attempts,
            },
        )
        print("   text:", live.text)

        # 2. Replay offline.
        _block_network()
        replay = base.model_copy(update={"llm_mode": LLMMode.REPLAY})
        again = await Gateway(sf, replay).call("smoke", MESSAGES)
        if again.text != live.text:
            raise RuntimeError("replay differs from recording")
        print("2. replay offline: identical output, mode =", again.mode)

        # 3. Budget cap US$0.01 on a throwaway run.
        async with sf() as db, db.begin():
            user = User(
                email=f"smoke-{secrets.token_hex(4)}@example.invalid",
                display_name="smoke",
                password_hash="!unusable",  # noqa: S106 - not a hash: login impossible
                is_active=False,
            )
            db.add(user)
            await db.flush()
            project = Project(owner_id=user.id, title="Smoke", idea_text="Budget cap smoke test.")
            db.add(project)
            await db.flush()
            run = await service.create_run(db, project, Decimal("0.01"))
            await service.start_run(db, run.id)
            run_id = run.id
        try:
            await Gateway(sf, record, client=_NoNetworkClient()).call(
                "smoke", MESSAGES, run_id=run_id
            )
        except BudgetExceededError as exc:
            print("3. budget: refused before any request:", exc)
        else:
            raise AssertionError("call over the cap was not refused")
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
