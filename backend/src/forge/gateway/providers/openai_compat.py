"""Adapter for OpenAI-compatible chat APIs (OpenAI, xAI, Gemini, Groq, Mistral, Ollama, …).

Plain ``httpx``: ``GET {base}/models`` and ``POST {base}/chat/completions``. Redirects are not
followed. Error bodies are reduced to a short message and never include the key.
"""

from __future__ import annotations

from typing import Any

import httpx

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
    inline_documents,
    schema_instruction,
)
from forge.gateway.providers.catalog import PRESETS

_STOP: dict[str | None, StopReason] = {
    "stop": "end",
    "end_turn": "end",
    "length": "max_tokens",
    "content_filter": "refusal",
}


class OpenAICompatAdapter:
    def __init__(
        self, timeout: float, list_timeout: float, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._timeout = timeout
        self._list_timeout = list_timeout
        self._transport = transport

    def _client(self, conn: Connection, timeout: float) -> httpx.AsyncClient:
        headers = {"Accept": "application/json"}
        if conn.api_key:
            headers["Authorization"] = f"Bearer {conn.api_key}"
        return httpx.AsyncClient(
            base_url=conn.base_url.rstrip("/") + "/",
            headers=headers,
            timeout=timeout,
            follow_redirects=False,
            transport=self._transport,
        )

    def build_body(self, conn: Connection, request: LLMRequest) -> dict[str, Any]:
        preset = PRESETS[conn.preset]
        system = request.system
        native_schema = request.json_schema is not None and preset.json_schema
        if request.json_schema is not None and not native_schema:
            system += schema_instruction(request.json_schema)
        msgs: list[dict[str, Any]] = [{"role": "system", "content": system}]
        for i, m in enumerate(request.messages):
            content = m["content"]
            if i == 0 and request.documents:
                content = inline_documents(request.documents) + str(content)
            msgs.append({"role": m["role"], "content": content})
        body: dict[str, Any] = {
            "model": request.model,
            "messages": msgs,
            preset.max_tokens_param: request.max_tokens,
        }
        if native_schema:
            body["response_format"] = {
                "type": "json_schema",
                "json_schema": {"name": "output", "schema": request.json_schema},
            }
        return body

    async def complete(self, conn: Connection, request: LLMRequest) -> ProviderResponse:
        async with self._client(conn, self._timeout) as client:
            data = await _send(client, "POST", "chat/completions", self.build_body(conn, request))
        try:
            choice = data["choices"][0]
            message = choice.get("message") or {}
            usage = data.get("usage") or {}
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderRequestError("unexpected response shape") from exc
        stop = "refusal" if message.get("refusal") else _STOP.get(choice.get("finish_reason"))
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        return ProviderResponse(
            text=message.get("content") or "",
            stop_reason=stop or "other",
            model=data.get("model") or request.model,
            usage=TokenUsage(
                input_tokens=max((usage.get("prompt_tokens") or 0) - cached, 0),
                output_tokens=usage.get("completion_tokens") or 0,
                cache_read_tokens=cached,
            ),
        )

    async def list_models(self, conn: Connection) -> list[ModelInfo]:
        async with self._client(conn, self._list_timeout) as client:
            data = await _send(client, "GET", "models", None)
        items = data.get("data") if isinstance(data, dict) else None
        if not isinstance(items, list):
            raise ProviderRequestError("unexpected model list shape")
        models = []
        for item in items:
            if isinstance(item, dict) and isinstance(item.get("id"), str):
                model_id = item["id"].removeprefix("models/")  # Gemini prefixes ids
                models.append(ModelInfo(id=model_id, name=str(item.get("name") or model_id)))
        return models


async def _send(
    client: httpx.AsyncClient, method: str, path: str, body: dict[str, Any] | None
) -> Any:
    try:
        response = await client.request(method, path, json=body)
    except httpx.TimeoutException as exc:
        raise ProviderTransientError("timeout") from exc
    except httpx.TransportError as exc:
        raise ProviderTransientError(f"network error ({type(exc).__name__})") from exc
    status = response.status_code
    if status in {401, 403}:
        raise ProviderAuthError("the provider rejected the API key")
    if status == 429 or status >= 500:
        raise ProviderTransientError(f"HTTP {status}", _retry_after(response))
    if 300 <= status < 400:
        raise ProviderRequestError(f"HTTP {status}: redirects are not followed")
    if status >= 400:
        raise ProviderRequestError(f"HTTP {status}: {_error_message(response)}")
    try:
        return response.json()
    except ValueError as exc:
        raise ProviderRequestError("response is not JSON") from exc


def _error_message(response: httpx.Response) -> str:
    try:
        err = response.json().get("error")
        msg = err.get("message") if isinstance(err, dict) else err
        return str(msg)[:200] if msg else "request rejected"
    except (ValueError, AttributeError):
        return "request rejected"


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after")
    try:
        return min(float(value), 60.0) if value else None
    except ValueError:
        return None
