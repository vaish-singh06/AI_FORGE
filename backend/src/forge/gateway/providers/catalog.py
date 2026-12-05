"""Provider presets and known model prices (ADR-012).

A preset fixes the base URL and adapter for a provider. Adding an OpenAI-compatible provider is
one entry here. Prices are USD per million tokens and must be VERIFIED against each provider's
pricing page before relying on them; unknown prices are entered by the user per run.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from forge.gateway.pricing import Price

AdapterKind = Literal["anthropic", "openai_compatible"]


@dataclass(frozen=True)
class Preset:
    id: str
    name: str
    adapter: AdapterKind
    base_url: str | None  # None: the user supplies one
    needs_key: bool = True
    custom_url: bool = False  # the user may (or must) set the base URL
    json_schema: bool = False  # native JSON-schema output mode
    max_tokens_param: str = "max_tokens"
    local: bool = False  # runs on the user's machine: default price 0


PRESETS: dict[str, Preset] = {
    p.id: p
    for p in [
        Preset(
            "anthropic", "Anthropic", "anthropic", "https://api.anthropic.com", json_schema=True
        ),
        Preset(
            "openai",
            "OpenAI",
            "openai_compatible",
            "https://api.openai.com/v1",
            json_schema=True,
            max_tokens_param="max_completion_tokens",
        ),
        Preset("xai", "xAI (Grok)", "openai_compatible", "https://api.x.ai/v1", json_schema=True),
        Preset(
            "gemini",
            "Google Gemini",
            "openai_compatible",
            "https://generativelanguage.googleapis.com/v1beta/openai",
            json_schema=True,
        ),
        Preset("groq", "Groq", "openai_compatible", "https://api.groq.com/openai/v1"),
        Preset("mistral", "Mistral", "openai_compatible", "https://api.mistral.ai/v1"),
        Preset("deepseek", "DeepSeek", "openai_compatible", "https://api.deepseek.com/v1"),
        Preset("openrouter", "OpenRouter", "openai_compatible", "https://openrouter.ai/api/v1"),
        Preset("together", "Together AI", "openai_compatible", "https://api.together.xyz/v1"),
        Preset(
            "ollama",
            "Ollama (local)",
            "openai_compatible",
            "http://localhost:11434/v1",
            needs_key=False,
            custom_url=True,
            # Ollama's grammar engine cannot compile FORGE's contracts (regex patterns):
            # "failed to parse grammar". The schema goes in the prompt; outputs still validated.
            json_schema=False,
            local=True,
        ),
        Preset(
            "custom",
            "Other OpenAI-compatible endpoint",
            "openai_compatible",
            None,
            needs_key=False,
            custom_url=True,
        ),
    ]
}

_D = Decimal
# (preset, model) -> price. Last checked 2026-12-05 — VERIFY before relying on these.
KNOWN_PRICES: dict[tuple[str, str], Price] = {
    ("anthropic", "claude-opus-5-5"): Price(_D("5"), _D("25"), _D("6.25"), _D("0.50")),
    ("anthropic", "claude-sonnet-5-5"): Price(_D("3"), _D("15"), _D("3.75"), _D("0.30")),
    ("anthropic", "claude-haiku-5-5"): Price(_D("1"), _D("5"), _D("1.25"), _D("0.10")),
}

FREE = Price(_D(0), _D(0), _D(0), _D(0))


def known_price(preset: str, model: str) -> Price | None:
    if (p := PRESETS.get(preset)) is not None and p.local:
        return FREE
    return KNOWN_PRICES.get((preset, model))


def price_from(input_per_mtok: Decimal, output_per_mtok: Decimal) -> Price:
    """A user-entered price. Cache tokens are billed at the input price (conservative)."""
    return Price(input_per_mtok, output_per_mtok, input_per_mtok, input_per_mtok)
