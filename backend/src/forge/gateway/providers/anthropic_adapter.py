"""Anthropic Messages API adapter (official SDK). The only module that imports ``anthropic``."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import anthropic

from forge.gateway.pricing import TokenUsage
from forge.gateway.providers.base import (
    Connection,
    LLMRequest,
    ModelInfo,
    ProviderAuthError,
    ProviderRequestError,
    ProviderResponse,
    ProviderTransientError,
    StopReason,
    schema_instruction,
)

#: Models that accept adaptive thinking, effort and JSON-schema output (Claude 4.6 and later).
_MODERN = re.compile(r"^claude-(opus|sonnet|haiku|fable|mythos)-(5|4-[6-9])")
_STOP: dict[str | None, StopReason] = {
    "end_turn": "end",
    "stop_sequence": "end",
    "max_tokens": "max_tokens",
    "model_context_window_exceeded": "max_tokens",
    "refusal": "refusal",
}

ClientFactory = Callable[[Connection], Any]


def _default_client(conn: Connection, timeout: float) -> Any:
    return anthropic.AsyncAnthropic(
        api_key=conn.api_key, base_url=conn.base_url, max_retries=0, timeout=timeout
    )


def _retry_after(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    value = response.headers.get("retry-after") if response is not None else None
    try:
        return min(float(value), 60.0) if value else None
    except ValueError:
        return None


class AnthropicAdapter:
    def __init__(self, timeout: float, client_factory: ClientFactory | None = None) -> None:
        self._timeout = timeout
        self._factory = client_factory or (lambda c: _default_client(c, timeout))

    def build_body(self, request: LLMRequest) -> dict[str, Any]:
        msgs = [dict(m) for m in request.messages]
        if request.documents:
            blocks: list[dict[str, Any]] = []
            for d in request.documents:
                block: dict[str, Any] = {
                    "type": "document",
                    "source": {"type": "text", "media_type": "text/plain", "data": d.text},
                    "title": d.title[:500],
                    "citations": {"enabled": d.citations},
                }
                if d.cache:
                    block["cache_control"] = {"type": "ephemeral"}
                blocks.append(block)
            first = msgs[0]
            content = first["content"]
            text = [{"type": "text", "text": content}] if isinstance(content, str) else content
            msgs[0] = {**first, "content": blocks + list(text)}
        body: dict[str, Any] = {
            "model": request.model,
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": msgs,
        }
        if any(d.cache for d in request.documents):
            # M4 D14: the system prompt and the cached document blocks form a shared prefix.
            body["system"] = [
                {"type": "text", "text": request.system, "cache_control": {"type": "ephemeral"}}
            ]
        uses_citations = any(d.citations for d in request.documents)
        if _MODERN.match(request.model):
            body["thinking"] = {"type": "adaptive"}
            output_config: dict[str, Any] = {"effort": request.effort}
            # Citations and structured output cannot be combined in one call (ADR-008).
            if request.json_schema is not None and not uses_citations:
                output_config["format"] = {"type": "json_schema", "schema": request.json_schema}
            body["output_config"] = output_config
        elif request.json_schema is not None:
            extra = schema_instruction(request.json_schema)
            if isinstance(body["system"], list):
                body["system"][0]["text"] += extra
            else:
                body["system"] = request.system + extra
        return body

    async def complete(self, conn: Connection, request: LLMRequest) -> ProviderResponse:
        client = self._factory(conn)
        try:
            async with client.messages.stream(**self.build_body(request)) as stream:
                message = await stream.get_final_message()
        except Exception as exc:
            raise _translate(exc) from exc
        text = "".join(b.text for b in message.content if getattr(b, "type", "") == "text")
        u = message.usage
        return ProviderResponse(
            text=text,
            stop_reason=_STOP.get(message.stop_reason, "other"),
            model=message.model,
            usage=TokenUsage(
                input_tokens=u.input_tokens or 0,
                output_tokens=u.output_tokens or 0,
                cache_read_tokens=u.cache_read_input_tokens or 0,
                cache_write_tokens=u.cache_creation_input_tokens or 0,
            ),
        )

    async def list_models(self, conn: Connection) -> list[ModelInfo]:
        client = self._factory(conn)
        try:
            return [
                ModelInfo(id=m.id, name=m.display_name or m.id)
                async for m in client.models.list(limit=100)
            ]
        except Exception as exc:
            raise _translate(exc) from exc


def _translate(exc: Exception) -> Exception:
    if isinstance(exc, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
        return ProviderAuthError("the provider rejected the API key")
    if isinstance(
        exc, anthropic.RateLimitError | anthropic.InternalServerError | anthropic.APIConnectionError
    ):
        return ProviderTransientError(type(exc).__name__, _retry_after(exc))
    if isinstance(exc, anthropic.APIStatusError):
        if exc.status_code >= 500:
            return ProviderTransientError(f"API error {exc.status_code}", _retry_after(exc))
        return ProviderRequestError(f"API error {exc.status_code}")
    return exc
