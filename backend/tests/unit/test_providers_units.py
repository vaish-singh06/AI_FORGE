"""ADR-012 units: key encryption, base-URL guard, catalogue prices, model listing (no network)."""

import json
import socket
from collections.abc import Callable
from decimal import Decimal
from typing import Any

import httpx
import pytest

from forge.core import secrets
from forge.core.config import Settings
from forge.core.logging import _redact
from forge.gateway.providers.base import (
    Connection,
    ModelInfo,
    ProviderAuthError,
    ProviderRequestError,
    ProviderTransientError,
)
from forge.gateway.providers.catalog import FREE, PRESETS, known_price, price_from
from forge.gateway.providers.openai_compat import OpenAICompatAdapter
from forge.gateway.providers.urls import UnsafeURLError, check_base_url

LOCAL = ["localhost", "127.0.0.1", "ollama"]


# ---- secrets ----------------------------------------------------------------------------
def test_encrypt_roundtrip_is_randomised(make_settings: Callable[..., Settings]) -> None:
    s = make_settings()
    a = secrets.encrypt(s, "sk-secret-value-123", "ctx")
    b = secrets.encrypt(s, "sk-secret-value-123", "ctx")
    assert a != b  # fresh nonce every time
    assert b"sk-secret" not in a
    assert secrets.decrypt(s, a, "ctx") == "sk-secret-value-123"


def test_ciphertext_is_bound_to_its_context(make_settings: Callable[..., Settings]) -> None:
    s = make_settings()
    blob = secrets.encrypt(s, "k" * 20, "provider-credential:user-a:xai")
    with pytest.raises(secrets.SecretsError, match="context"):
        secrets.decrypt(s, blob, "provider-credential:user-b:xai")
    with pytest.raises(secrets.SecretsError, match="format"):
        secrets.decrypt(s, b"v0garbage", "x")


@pytest.mark.parametrize(
    ("key", "error"),
    [(None, "not set"), ("not base64!!", "base64"), ("c2hvcnQ=", "32 bytes")],
)
def test_bad_master_key_is_explicit(
    make_settings: Callable[..., Settings], key: str | None, error: str
) -> None:
    with pytest.raises(secrets.SecretsError, match=error):
        secrets.encrypt(make_settings(credential_encryption_key=key), "x", "ctx")


def test_key_hint_shows_only_last_four() -> None:
    assert secrets.key_hint("xai-abcdefghijkl1234") == "1234"
    assert secrets.key_hint("short") == ""


def test_provider_keys_are_redacted_from_logs() -> None:
    keys = ["sk-proj-abcdefghijklmnop1234", "xai-abcdefghijklmnop1234", "gsk_abcdefghijklmnop12"]
    for key in [*keys, "AIzaSyAbcdefghijklmnopqrstuv"]:
        assert key not in str(_redact({"msg": f"calling with {key}"}))


# ---- base URL guard (SSRF) --------------------------------------------------------------
def test_local_hosts_may_use_http() -> None:
    assert check_base_url("http://localhost:11434/v1/", LOCAL) == "http://localhost:11434/v1"
    assert check_base_url("http://ollama:11434/v1", LOCAL) == "http://ollama:11434/v1"


@pytest.mark.parametrize(
    ("url", "error"),
    [
        ("ftp://example.com", "absolute http"),
        ("http://example.com/v1", "use https"),
        ("http://169.254.169.254/latest", "use https"),
        ("https://user:pw@example.com/v1", "credentials"),
        ("https://example.com/v1?x=1", "query"),
    ],
)
def test_unsafe_urls_refused(url: str, error: str) -> None:
    with pytest.raises(UnsafeURLError, match=error):
        check_base_url(url, LOCAL)


def test_https_to_private_address_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def resolve(host: str, *a: Any, **k: Any) -> list[Any]:
        ip = {"internal.example": "10.0.0.5", "metadata.example": "169.254.169.254"}.get(
            host, "93.184.216.34"
        )
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", resolve)
    for host in ("internal.example", "metadata.example"):
        with pytest.raises(UnsafeURLError, match="non-public"):
            check_base_url(f"https://{host}/v1", LOCAL)
    assert check_base_url("https://api.example.com/v1", LOCAL) == "https://api.example.com/v1"


# ---- catalogue -----------------------------------------------------------------------------
def test_presets_are_complete() -> None:
    assert {"anthropic", "openai", "xai", "gemini", "ollama", "custom"} <= set(PRESETS)
    for p in PRESETS.values():
        assert p.base_url is None or p.base_url.startswith(("https://", "http://localhost"))
        assert p.base_url is not None or p.custom_url


def test_prices() -> None:
    assert known_price("anthropic", "claude-opus-5-5") is not None
    assert known_price("xai", "grok-unknown") is None  # user must enter it
    assert known_price("ollama", "anything") == FREE  # local models cost nothing
    p = price_from(Decimal(2), Decimal(10))
    assert (p.cache_read, p.cache_write) == (Decimal(2), Decimal(2))  # conservative


# ---- model listing (OpenAI-compatible) -----------------------------------------------------
def _adapter(handler: Callable[[httpx.Request], httpx.Response]) -> OpenAICompatAdapter:
    return OpenAICompatAdapter(5, 5, httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_list_models_sends_key_and_normalises_ids() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(
            200, json={"data": [{"id": "grok-4"}, {"id": "models/gemini-x"}, {"bad": 1}]}
        )

    models = await _adapter(handler).list_models(Connection("xai", "https://api.x.ai/v1", "k"))
    assert models == [ModelInfo("grok-4", "grok-4"), ModelInfo("gemini-x", "gemini-x")]
    assert str(seen[0].url) == "https://api.x.ai/v1/models"
    assert seen[0].headers["authorization"] == "Bearer k"


@pytest.mark.asyncio
async def test_keyless_local_provider_sends_no_auth_header() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"data": [{"id": "qwen"}]})

    await _adapter(handler).list_models(Connection("ollama", "http://localhost:11434/v1", None))
    assert "authorization" not in seen[0].headers


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response", "error"),
    [
        (httpx.Response(401), ProviderAuthError),
        (httpx.Response(403), ProviderAuthError),
        (httpx.Response(500), ProviderTransientError),
        (
            httpx.Response(302, headers={"location": "http://169.254.169.254/"}),
            ProviderRequestError,
        ),
        (httpx.Response(200, text="<html>"), ProviderRequestError),
        (httpx.Response(200, json={"models": []}), ProviderRequestError),
    ],
)
async def test_list_models_errors(response: httpx.Response, error: type[Exception]) -> None:
    with pytest.raises(error):
        await _adapter(lambda r: response).list_models(Connection("xai", "https://x.test", "k"))


@pytest.mark.asyncio
async def test_network_errors_are_transient_and_never_echo_the_key() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with pytest.raises(ProviderTransientError) as info:
        await _adapter(handler).list_models(Connection("xai", "https://x.test", "xai-SECRET"))
    assert "SECRET" not in str(info.value)


@pytest.mark.asyncio
async def test_openai_preset_uses_max_completion_tokens() -> None:
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "hi"}, "finish_reason": "stop"}]}
        )

    from forge.gateway.providers.base import LLMRequest

    req = LLMRequest(model="gpt-x", system="s", messages=[{"role": "user", "content": "q"}],
                     max_tokens=50)  # fmt: skip
    out = await _adapter(handler).complete(
        Connection("openai", "https://api.openai.com/v1", "k"), req
    )
    assert bodies[0]["max_completion_tokens"] == 50 and "max_tokens" not in bodies[0]
    assert (out.text, out.stop_reason, out.model) == ("hi", "end", "gpt-x")


# ---- Anthropic model listing (fake SDK client) ---------------------------------------------
class _FakeModels:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def list(self, limit: int) -> Any:
        error = self.error

        async def gen() -> Any:
            if error:
                raise error
            from types import SimpleNamespace

            yield SimpleNamespace(id="claude-opus-5-5", display_name="Claude Opus 5.5")
            yield SimpleNamespace(id="claude-x", display_name=None)

        return gen()


@pytest.mark.asyncio
async def test_anthropic_list_models_and_auth_error() -> None:
    import anthropic  # noqa: TID251 - building a fake SDK error

    from forge.gateway.providers.anthropic_adapter import AnthropicAdapter

    conn = Connection("anthropic", "https://api.anthropic.com", "k")
    ok = AnthropicAdapter(5, lambda c: type("C", (), {"models": _FakeModels()})())
    assert await ok.list_models(conn) == [
        ModelInfo("claude-opus-5-5", "Claude Opus 5.5"),
        ModelInfo("claude-x", "claude-x"),
    ]
    req = httpx.Request("GET", "https://api.anthropic.com/v1/models")
    err = anthropic.AuthenticationError("no", response=httpx.Response(401, request=req), body=None)
    bad = AnthropicAdapter(5, lambda c: type("C", (), {"models": _FakeModels(err)})())
    with pytest.raises(ProviderAuthError):
        await bad.list_models(conn)
