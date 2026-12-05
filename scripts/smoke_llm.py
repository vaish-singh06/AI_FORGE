"""M1 P8 real-call smoke test for ANY provider (TC-M1.4, TC-M1.5, AC-P8.1; ADR-012).

Configure the target with environment variables, then run from ``backend/``:

    SMOKE_PROVIDER=ollama SMOKE_MODEL=qwen2.5:0.5b SMOKE_BASE_URL=http://localhost:11434/v1 \\
        uv run --env-file ../.env python ../scripts/smoke_llm.py

    SMOKE_PROVIDER=xai SMOKE_MODEL=grok-4 SMOKE_API_KEY=... SMOKE_PRICE_IN=3 SMOKE_PRICE_OUT=15 \\
        uv run --env-file ../.env python ../scripts/smoke_llm.py

Variables: SMOKE_PROVIDER (a preset id), SMOKE_MODEL, SMOKE_API_KEY (if the provider needs
one), SMOKE_BASE_URL (custom/local presets), SMOKE_PRICE_IN / SMOKE_PRICE_OUT (USD per
million tokens, needed when FORGE has no known price; local models default to 0).

1. One real call to the ``smoke`` agent in ``record`` mode; prints the ``llm_calls`` row.
2. The same request in ``replay`` mode with outbound sockets blocked: output must match.
3. A run capped at US$0.01 and priced like a paid model (US$10 / US$50 per million tokens):
   the next call is refused before any request is made.

Writes one fixture to backend/fixtures/llm/. The key is read from the environment only and is
never printed or stored.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import socket
import sys
from decimal import Decimal
from typing import Any, NoReturn

from sqlalchemy import select

from forge.core.config import LLMMode, get_settings
from forge.db.session import create_engine, create_session_factory
from forge.gateway.client import Gateway, ModelTarget
from forge.gateway.errors import BudgetExceededError
from forge.gateway.providers.base import (
    Adapter,
    Connection,
    LLMRequest,
    ModelInfo,
    ProviderResponse,
)
from forge.gateway.providers.catalog import PRESETS, known_price, price_from
from forge.gateway.providers.urls import check_base_url
from forge.models import LLMCall, Project, Run, User
from forge.pipeline import service

MESSAGES = [{"role": "user", "content": "In one sentence: what is a hostel mess bill?"}]


class _MustNotCall:
    """Stands in for every adapter: any use means a request would have been sent."""

    async def complete(self, conn: Connection, request: LLMRequest) -> ProviderResponse:
        raise AssertionError("budget check let a request through")

    async def list_models(self, conn: Connection) -> list[ModelInfo]:
        raise AssertionError("not used")


def _block_network() -> None:
    def refuse(*_a: Any, **_k: Any) -> NoReturn:
        raise OSError("network disabled for replay check")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.create_connection = refuse


def _target(allowed_hosts: list[str]) -> ModelTarget:
    provider = os.environ.get("SMOKE_PROVIDER", "")
    model = os.environ.get("SMOKE_MODEL", "")
    preset = PRESETS.get(provider)
    if preset is None or not model:
        raise SystemExit(f"set SMOKE_PROVIDER (one of {', '.join(PRESETS)}) and SMOKE_MODEL")
    key = os.environ.get("SMOKE_API_KEY") or None
    if preset.needs_key and not key:
        raise SystemExit(f"{preset.name} needs SMOKE_API_KEY")
    base_url = os.environ.get("SMOKE_BASE_URL") or preset.base_url or ""
    if preset.custom_url:
        base_url = check_base_url(base_url, allowed_hosts)
    price = known_price(provider, model)
    if price is None:
        try:
            price = price_from(
                Decimal(os.environ["SMOKE_PRICE_IN"]), Decimal(os.environ["SMOKE_PRICE_OUT"])
            )
        except KeyError:
            raise SystemExit("unknown price: set SMOKE_PRICE_IN and SMOKE_PRICE_OUT") from None
    return ModelTarget(provider, model, base_url, key, price)


async def _capped_run(sf: Any) -> Any:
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
        return run.id


async def main() -> int:
    base = get_settings()
    target = _target(base.custom_provider_hosts)
    engine = create_engine(base)
    sf = create_session_factory(engine)
    try:
        # 1. Real call, recorded.
        record = base.model_copy(update={"llm_mode": LLMMode.RECORD})
        live = await Gateway(sf, record).call("smoke", MESSAGES, target=target)
        async with sf() as db:
            row = await db.scalar(select(LLMCall).where(LLMCall.id == live.call_id))
        if row is None:
            raise RuntimeError("llm_calls row missing")
        fields = (
            "provider",
            "model",
            "prompt_version",
            "outcome",
            "stop_reason",
            "input_tokens",
            "output_tokens",
            "cost_usd",
            "latency_ms",
            "attempts",
        )
        print("1. record:", {f: str(getattr(row, f)) for f in fields})
        print("   text:", live.text.strip()[:300])

        # 2. Replay offline.
        _block_network()
        replay = base.model_copy(update={"llm_mode": LLMMode.REPLAY})
        again = await Gateway(sf, replay).call("smoke", MESSAGES, target=target)
        if again.text != live.text:
            raise RuntimeError("replay differs from recording")
        print("2. replay offline: identical output, mode =", again.mode)

        # 3. Budget cap: a throwaway run priced like a paid model.
        paid_price = price_from(Decimal(10), Decimal(50))
        paid = ModelTarget(target.provider, target.model, target.base_url, None, paid_price)
        run_id = await _capped_run(sf)
        never: Adapter = _MustNotCall()
        blocked = Gateway(sf, record, adapters={"anthropic": never, "openai_compatible": never})
        try:
            await blocked.call("smoke", MESSAGES, run_id=run_id, target=paid)
        except BudgetExceededError as exc:
            async with sf() as db:
                fresh = await db.get(Run, run_id)
            print("3. budget: refused before any request:", exc)
            print("   run cost still US$", fresh.cost_usd if fresh else "?")
        else:
            raise AssertionError("call over the cap was not refused")
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
