"""The LLM gateway: every model call goes through here, whatever the provider (ADR-012).

For every call it: loads the agent's prompt, resolves the run's chosen provider and model,
checks the run's budget, calls the provider through its adapter (or replays a fixture), retries
transient errors, rejects refusals and truncation, validates structured output, writes an
``llm_calls`` row and adds the cost to the run.
"""

from __future__ import annotations

import asyncio
import random
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from forge.core import secrets
from forge.core.config import LLMMode, Settings
from forge.core.logging import get_logger
from forge.gateway import fixtures
from forge.gateway.errors import (
    BudgetExceededError,
    GatewayError,
    LLMRefusedError,
    LLMSchemaError,
    LLMTruncatedError,
)
from forge.gateway.pricing import Price, TokenUsage, cost_of, worst_case_cost
from forge.gateway.prompts import Prompt, load_prompt
from forge.gateway.providers import adapter_for, make_adapters
from forge.gateway.providers.base import (
    Adapter,
    Connection,
    Document,
    LLMRequest,
    ProviderResponse,
    ProviderTransientError,
)
from forge.gateway.providers.catalog import FREE, PRESETS, known_price, price_from
from forge.gateway.providers.urls import check_base_url
from forge.models import LLMCall, ProviderCredential, Run
from forge.models.providers import secret_context
from forge.pipeline.events import emit

__all__ = ["Document", "Gateway", "LLMResult", "ModelTarget"]

log = get_logger("forge.gateway")


@dataclass(frozen=True)
class ModelTarget:
    """Which model to call and how to reach it. ``api_key`` lives only in memory."""

    provider: str
    model: str
    base_url: str
    api_key: str | None
    price: Price

    @property
    def connection(self) -> Connection:
        return Connection(self.provider, self.base_url, self.api_key)


@dataclass(frozen=True)
class LLMResult:
    text: str
    parsed: BaseModel | None
    stop_reason: str | None
    usage: TokenUsage
    cost_usd: Decimal
    latency_ms: int
    call_id: uuid.UUID
    mode: str


_STUB_TARGET = ModelTarget("stub", "stub", "", None, FREE)


class Gateway:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        adapters: dict[str, Adapter] | None = None,
        sleep: Any = asyncio.sleep,
    ) -> None:
        self.sf = session_factory
        self.settings = settings
        self.adapters = adapters if adapters is not None else make_adapters(settings)
        self._sleep = sleep

    # ---- public ------------------------------------------------------------------------
    async def call(
        self,
        agent: str,
        messages: list[dict[str, Any]],
        *,
        run_id: uuid.UUID | None = None,
        target: ModelTarget | None = None,
        documents: list[Document] | None = None,
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResult:
        prompt = load_prompt(self.settings.prompts_dir, agent)
        mode = self.settings.llm_mode
        charged = mode in {LLMMode.LIVE, LLMMode.RECORD}
        if target is None:
            target = await self._target_for_run(run_id, need_key=charged)
        if target is None:
            if mode is not LLMMode.STUB:
                raise GatewayError("no model chosen: start the run with a provider and model")
            target = _STUB_TARGET
        request = LLMRequest(
            model=target.model,
            system=prompt.system,
            messages=[dict(m) for m in messages],
            max_tokens=prompt.meta.max_tokens,
            documents=list(documents or []),
            json_schema=output_schema.model_json_schema() if output_schema else None,
            effort=prompt.meta.effort,
        )
        digest = fixtures.request_hash(_hash_view(target, request, prompt))

        if run_id is not None and charged:
            await self._check_budget(run_id, prompt, target, request, digest, mode)

        started = time.monotonic()
        attempts = 0
        try:
            response, attempts = await self._respond(target, request, digest, prompt, mode)
            self._check_stop_reason(response)
            parsed = self._parse(response.text, output_schema)
        except GatewayError as exc:
            await self._log_call(
                run_id, prompt, target, digest, mode, _outcome(exc), None, started, attempts, exc
            )
            raise
        cost = cost_of(target.price, response.usage) if charged else Decimal(0)
        call_id = await self._log_call(
            run_id, prompt, target, digest, mode, "ok", response, started, attempts, None, cost=cost
        )
        return LLMResult(
            text=response.text,
            parsed=parsed,
            stop_reason=response.stop_reason,
            usage=response.usage,
            cost_usd=cost,
            latency_ms=int((time.monotonic() - started) * 1000),
            call_id=call_id,
            mode=mode.value,
        )

    # ---- target ------------------------------------------------------------------------------
    async def _target_for_run(
        self, run_id: uuid.UUID | None, *, need_key: bool
    ) -> ModelTarget | None:
        if run_id is None:
            return None
        async with self.sf() as db:
            run = await db.get(Run, run_id)
            if run is None:
                raise GatewayError(f"run {run_id} not found")
            if run.provider is None or run.model is None:
                return None
            cred_id = run.credential_id
            cred = await db.get(ProviderCredential, cred_id) if cred_id else None
        preset = PRESETS.get(run.provider)
        if preset is None:
            raise GatewayError(f"unknown provider {run.provider!r}")
        if cred is None and (preset.needs_key or preset.custom_url) and need_key:
            raise GatewayError("the provider credential for this run was deleted")
        api_key: str | None = None
        if need_key and cred is not None and cred.key_ciphertext is not None:
            try:
                api_key = secrets.decrypt(
                    self.settings, cred.key_ciphertext, secret_context(cred.user_id, cred.provider)
                )
            except secrets.SecretsError as exc:
                raise GatewayError(f"cannot use the stored key: {exc}") from exc
        base_url = (cred.base_url if cred else None) or preset.base_url or ""
        if need_key and preset.custom_url:
            base_url = check_base_url(base_url, self.settings.custom_provider_hosts)
        price = known_price(run.provider, run.model) or price_from(
            run.price_input_per_mtok or Decimal(0), run.price_output_per_mtok or Decimal(0)
        )
        return ModelTarget(run.provider, run.model, base_url, api_key, price)

    # ---- budget ----------------------------------------------------------------------------
    async def _check_budget(
        self,
        run_id: uuid.UUID,
        prompt: Prompt,
        target: ModelTarget,
        request: LLMRequest,
        digest: str,
        mode: LLMMode,
    ) -> None:
        chars = len(str(request.messages)) + len(request.system)
        chars += sum(len(d.text) for d in request.documents)
        if request.json_schema is not None:
            chars += len(str(request.json_schema))
        estimate = worst_case_cost(target.price, chars, request.max_tokens)
        message: str | None = None
        async with self.sf() as db, db.begin():
            run = await db.get(Run, run_id, with_for_update=True)
            if run is None:
                raise GatewayError(f"run {run_id} not found")
            if run.cost_usd + estimate > run.cost_cap_usd:
                message = (
                    f"Next call (up to US${estimate}) would exceed the cap: "
                    f"spent US${run.cost_usd} of US${run.cost_cap_usd}"
                )
                db.add(
                    LLMCall(
                        run_id=run_id,
                        agent=prompt.agent,
                        provider=target.provider,
                        model=target.model,
                        prompt_version=prompt.meta.version,
                        request_hash=digest,
                        mode=mode.value,
                        outcome="budget",
                        attempts=0,
                        error=message,
                    )
                )
        # Raised only after the transaction committed, so the refusal is recorded.
        if message is not None:
            raise BudgetExceededError(message)

    # ---- calling ---------------------------------------------------------------------------
    async def _respond(
        self,
        target: ModelTarget,
        request: LLMRequest,
        digest: str,
        prompt: Prompt,
        mode: LLMMode,
    ) -> tuple[ProviderResponse, int]:
        if mode is LLMMode.REPLAY:
            return fixtures.load(self.settings.llm_fixtures_dir, digest), 0
        if mode is LLMMode.STUB:
            text = '{"stub": true, "agent": "' + prompt.agent + '"}'
            return ProviderResponse(text, "end", target.model, TokenUsage()), 0
        response, attempts = await self._live_with_retries(target, request)
        if mode is LLMMode.RECORD:
            fixtures.save(self.settings.llm_fixtures_dir, digest, prompt.meta.version, response)
        return response, attempts

    async def _live_with_retries(
        self, target: ModelTarget, request: LLMRequest
    ) -> tuple[ProviderResponse, int]:
        adapter = adapter_for(self.adapters, target.provider)
        attempt = 0
        while True:
            attempt += 1
            try:
                return await adapter.complete(target.connection, request), attempt
            except ProviderTransientError as exc:
                if attempt >= self.settings.llm_max_attempts:
                    raise GatewayError(f"{exc} after {attempt} attempts") from exc
                delay = exc.retry_after if exc.retry_after is not None else 2**attempt
                log.warning("llm_retry", attempt=attempt, error=str(exc), delay=delay)
                await self._sleep(delay * random.uniform(1.0, 1.25))  # noqa: S311 - jitter

    # ---- result checks ---------------------------------------------------------------------
    @staticmethod
    def _check_stop_reason(response: ProviderResponse) -> None:
        if response.stop_reason == "refusal":
            raise LLMRefusedError("the model refused this request")
        if response.stop_reason == "max_tokens":
            raise LLMTruncatedError("output truncated (max_tokens)")

    @staticmethod
    def _parse(text: str, schema: type[BaseModel] | None) -> BaseModel | None:
        if schema is None:
            return None
        try:
            return schema.model_validate_json(_strip_fences(text))
        except ValidationError as exc:
            details = tuple(
                f"{'.'.join(str(p) for p in err['loc']) or '(root)'}: {err['msg']}"
                for err in exc.errors(include_url=False, include_input=False)[:8]
            )
            raise LLMSchemaError(
                f"output does not match {schema.__name__}: {exc.error_count()} errors",
                text=text[:20_000],
                details=details,
            ) from exc

    # ---- logging ---------------------------------------------------------------------------
    async def _log_call(
        self,
        run_id: uuid.UUID | None,
        prompt: Prompt,
        target: ModelTarget,
        digest: str,
        mode: LLMMode,
        outcome: str,
        response: ProviderResponse | None,
        started: float,
        attempts: int,
        error: Exception | None,
        *,
        cost: Decimal = Decimal(0),
    ) -> uuid.UUID:
        latency_ms = int((time.monotonic() - started) * 1000)
        usage = response.usage if response else TokenUsage()
        async with self.sf() as db, db.begin():
            row = LLMCall(
                run_id=run_id,
                agent=prompt.agent,
                provider=target.provider,
                model=(response.model if response else target.model)[:120],
                prompt_version=prompt.meta.version,
                request_hash=digest,
                mode=mode.value,
                outcome=outcome,
                stop_reason=response.stop_reason if response else None,
                input_tokens=usage.input_tokens,
                output_tokens=usage.output_tokens,
                cache_read_tokens=usage.cache_read_tokens,
                cache_write_tokens=usage.cache_write_tokens,
                cost_usd=cost,
                latency_ms=latency_ms,
                attempts=max(attempts, 1) if mode in {LLMMode.LIVE, LLMMode.RECORD} else 1,
                error=f"{type(error).__name__}: {error}"[:2000] if error else None,
            )
            db.add(row)
            await db.flush()
            if run_id is not None and cost:
                new_total = await db.scalar(
                    update(Run)
                    .where(Run.id == run_id)
                    .values(cost_usd=Run.cost_usd + cost)
                    .returning(Run.cost_usd)
                )
                await emit(
                    db,
                    run_id,
                    "cost_update",
                    message=f"{prompt.agent}: US${cost}",
                    data={
                        "call_cost_usd": str(cost),
                        "run_cost_usd": str(new_total),
                        "agent": prompt.agent,
                    },
                )
            log.info(
                "llm_call",
                agent=prompt.agent,
                provider=target.provider,
                model=target.model,
                mode=mode.value,
                outcome=outcome,
                latency_ms=latency_ms,
                cost_usd=str(cost),
            )
            return row.id


def _hash_view(target: ModelTarget, request: LLMRequest, prompt: Prompt) -> dict[str, Any]:
    """Everything that determines the output: a recording never replays for another model."""
    return {
        "provider": target.provider,
        "model": request.model,
        "system": request.system,
        "messages": request.messages,
        "documents": [[d.title, d.text, d.citations] for d in request.documents],
        "max_tokens": request.max_tokens,
        "json_schema": request.json_schema,
        "effort": request.effort,
        "prompt_version": prompt.meta.version,
    }


def _strip_fences(text: str) -> str:
    """Models without a native JSON mode sometimes wrap JSON in a code fence."""
    t = text.strip()
    if t.startswith("```") and t.endswith("```"):
        t = t[3:-3]
        t = t.split("\n", 1)[1] if "\n" in t and not t.lstrip().startswith("{") else t
    return t.strip()


def _outcome(exc: GatewayError) -> str:
    if isinstance(exc, LLMRefusedError):
        return "refused"
    if isinstance(exc, LLMTruncatedError):
        return "truncated"
    return "error"
