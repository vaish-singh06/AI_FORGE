"""The LLM gateway: the ONLY module allowed to call the Anthropic SDK (lint-enforced).

For every call it: loads the agent's prompt, checks the run's budget, calls the model
(or replays a fixture), retries transient errors, rejects refusals and truncation,
validates structured output, writes an ``llm_calls`` row and adds the cost to the run.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ValidationError
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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
from forge.gateway.fixtures import RecordedResponse
from forge.gateway.pricing import ALLOWED_MODELS, TokenUsage, cost_of, worst_case_cost
from forge.gateway.prompts import Prompt, load_prompt
from forge.models import LLMCall, Run
from forge.pipeline.events import emit

log = get_logger("forge.gateway")


@dataclass(frozen=True)
class Document:
    """Untrusted text passed as a document block (never as instructions)."""

    title: str
    text: str
    citations: bool = False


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


class Gateway:
    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        settings: Settings,
        *,
        client: Any = None,
        sleep: Any = asyncio.sleep,
    ) -> None:
        self.sf = session_factory
        self.settings = settings
        self._client = client
        self._sleep = sleep

    # ---- public ------------------------------------------------------------------------
    async def call(
        self,
        agent: str,
        messages: list[dict[str, Any]],
        *,
        run_id: uuid.UUID | None = None,
        documents: list[Document] | None = None,
        output_schema: type[BaseModel] | None = None,
    ) -> LLMResult:
        prompt = load_prompt(self.settings.prompts_dir, agent)
        request = self._build_request(prompt, messages, documents or [], output_schema)
        digest = fixtures.request_hash(request)
        mode = self.settings.llm_mode

        if run_id is not None and mode in {LLMMode.LIVE, LLMMode.RECORD}:
            await self._check_budget(run_id, prompt, request, digest, mode)

        started = time.monotonic()
        attempts = 0
        try:
            response, attempts = await self._respond(request, digest, prompt, mode)
            self._check_stop_reason(response)
            parsed = self._parse(response.text, output_schema)
        except GatewayError as exc:
            await self._log_call(
                run_id,
                prompt,
                digest,
                mode,
                _outcome(exc),
                None,
                TokenUsage(),
                started,
                attempts,
                exc,
            )
            raise
        charged = mode in {LLMMode.LIVE, LLMMode.RECORD}
        priced_model = response.model if response.model in ALLOWED_MODELS else prompt.meta.model
        cost = cost_of(priced_model, response.usage)
        call_id = await self._log_call(
            run_id,
            prompt,
            digest,
            mode,
            "ok",
            response,
            response.usage,
            started,
            attempts,
            None,
            cost=cost if charged else Decimal(0),
        )
        return LLMResult(
            text=response.text,
            parsed=parsed,
            stop_reason=response.stop_reason,
            usage=response.usage,
            cost_usd=cost if charged else Decimal(0),
            latency_ms=int((time.monotonic() - started) * 1000),
            call_id=call_id,
            mode=mode.value,
        )

    # ---- request ---------------------------------------------------------------------------
    def _build_request(
        self,
        prompt: Prompt,
        messages: list[dict[str, Any]],
        documents: list[Document],
        output_schema: type[BaseModel] | None,
    ) -> dict[str, Any]:
        msgs = [dict(m) for m in messages]
        if documents:
            blocks: list[dict[str, Any]] = [
                {
                    "type": "document",
                    "source": {"type": "text", "media_type": "text/plain", "data": d.text},
                    "title": d.title[:500],
                    "citations": {"enabled": d.citations},
                }
                for d in documents
            ]
            first = msgs[0]
            content = first["content"]
            text_blocks = (
                [{"type": "text", "text": content}] if isinstance(content, str) else list(content)
            )
            msgs[0] = {**first, "content": blocks + text_blocks}
        output_config: dict[str, Any] = {"effort": prompt.meta.effort}
        # Citations and structured output cannot be combined in one call (ADR-008).
        uses_citations = any(d.citations for d in documents)
        if output_schema is not None and not uses_citations:
            output_config["format"] = {
                "type": "json_schema",
                "schema": output_schema.model_json_schema(),
            }
        return {
            "model": prompt.meta.model,
            "max_tokens": prompt.meta.max_tokens,
            "system": prompt.system,
            "messages": msgs,
            "thinking": {"type": "adaptive"},
            "output_config": output_config,
            "prompt_version": prompt.meta.version,  # part of the hash, stripped before sending
        }

    # ---- budget ----------------------------------------------------------------------------
    async def _check_budget(
        self, run_id: uuid.UUID, prompt: Prompt, request: dict[str, Any], digest: str, mode: LLMMode
    ) -> None:
        chars = len(json.dumps(request["messages"])) + len(request["system"])
        estimate = worst_case_cost(prompt.meta.model, chars, prompt.meta.max_tokens)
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
                        model=prompt.meta.model,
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
        self, request: dict[str, Any], digest: str, prompt: Prompt, mode: LLMMode
    ) -> tuple[RecordedResponse, int]:
        if mode is LLMMode.REPLAY:
            return fixtures.load(self.settings.llm_fixtures_dir, digest), 0
        if mode is LLMMode.STUB:
            text = json.dumps({"stub": True, "agent": prompt.agent})
            return RecordedResponse(text, "end_turn", prompt.meta.model, TokenUsage()), 0
        response, attempts = await self._live_with_retries(request)
        if mode is LLMMode.RECORD:
            fixtures.save(self.settings.llm_fixtures_dir, digest, prompt.meta.version, response)
        return response, attempts

    def _sdk(self) -> Any:
        if self._client is None:
            import anthropic  # only here: the gateway is the one place allowed to import it

            key = self.settings.anthropic_api_key
            if key is None or not key.get_secret_value():
                raise GatewayError("ANTHROPIC_API_KEY is not set; use LLM_MODE=stub or replay")
            self._client = anthropic.AsyncAnthropic(
                api_key=key.get_secret_value(), max_retries=0, timeout=self.settings.llm_timeout_s
            )
        return self._client

    async def _live_with_retries(self, request: dict[str, Any]) -> tuple[RecordedResponse, int]:
        import anthropic

        retryable = (
            anthropic.RateLimitError,
            anthropic.InternalServerError,
            anthropic.APIConnectionError,  # includes timeouts
        )
        body = {k: v for k, v in request.items() if k != "prompt_version"}
        attempt = 0
        while True:
            attempt += 1
            try:
                async with self._sdk().messages.stream(**body) as stream:
                    message = await stream.get_final_message()
                return _to_recorded(message), attempt
            except retryable as exc:
                if attempt >= self.settings.llm_max_attempts:
                    raise GatewayError(f"{type(exc).__name__} after {attempt} attempts") from exc
                retry_after = _retry_after(exc)
                delay = retry_after if retry_after is not None else 2**attempt
                log.warning(
                    "llm_retry", attempt=attempt, error_type=type(exc).__name__, delay=delay
                )
                await self._sleep(delay * random.uniform(1.0, 1.25))  # noqa: S311 - jitter
            except anthropic.APIStatusError as exc:
                raise GatewayError(f"API error {exc.status_code}") from exc

    # ---- result checks ---------------------------------------------------------------------
    @staticmethod
    def _check_stop_reason(response: RecordedResponse) -> None:
        if response.stop_reason == "refusal":
            raise LLMRefusedError("the model refused this request")
        if response.stop_reason in {"max_tokens", "model_context_window_exceeded"}:
            raise LLMTruncatedError(f"output truncated ({response.stop_reason})")

    @staticmethod
    def _parse(text: str, schema: type[BaseModel] | None) -> BaseModel | None:
        if schema is None:
            return None
        try:
            return schema.model_validate_json(text)
        except ValidationError as exc:
            raise LLMSchemaError(
                f"output does not match {schema.__name__}: {exc.error_count()} errors"
            ) from exc

    # ---- logging ---------------------------------------------------------------------------
    async def _log_call(
        self,
        run_id: uuid.UUID | None,
        prompt: Prompt,
        digest: str,
        mode: LLMMode,
        outcome: str,
        response: RecordedResponse | None,
        usage: TokenUsage,
        started: float,
        attempts: int,
        error: Exception | None,
        *,
        cost: Decimal = Decimal(0),
    ) -> uuid.UUID:
        latency_ms = int((time.monotonic() - started) * 1000)
        async with self.sf() as db, db.begin():
            row = LLMCall(
                run_id=run_id,
                agent=prompt.agent,
                model=response.model if response else prompt.meta.model,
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
                mode=mode.value,
                outcome=outcome,
                latency_ms=latency_ms,
                cost_usd=str(cost),
            )
            return row.id


def _outcome(exc: GatewayError) -> str:
    if isinstance(exc, LLMRefusedError):
        return "refused"
    if isinstance(exc, LLMTruncatedError):
        return "truncated"
    return "error"


def _retry_after(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    value = response.headers.get("retry-after") if response is not None else None
    try:
        return min(float(value), 60.0) if value else None
    except ValueError:
        return None


def _to_recorded(message: Any) -> RecordedResponse:
    text = "".join(block.text for block in message.content if getattr(block, "type", "") == "text")
    usage = message.usage
    return RecordedResponse(
        text=text,
        stop_reason=message.stop_reason,
        model=message.model,
        usage=TokenUsage(
            input_tokens=usage.input_tokens or 0,
            output_tokens=usage.output_tokens or 0,
            cache_read_tokens=usage.cache_read_input_tokens or 0,
            cache_write_tokens=usage.cache_creation_input_tokens or 0,
        ),
    )
