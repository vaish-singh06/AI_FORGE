"""Model prices and cost maths. Money is Decimal, in USD.

Prices are USD per million tokens. VERIFY against https://www.anthropic.com/pricing before
relying on them; change them here (one place) and note the date.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal

MTOK = Decimal(1_000_000)
CENT_PRECISION = Decimal("0.000001")


@dataclass(frozen=True)
class Price:
    input: Decimal
    output: Decimal
    cache_write: Decimal  # 5-minute cache writes
    cache_read: Decimal


# Last checked: 2026-12-05 (verify; see module docstring).
PRICES: dict[str, Price] = {
    "claude-opus-5-5": Price(Decimal("5"), Decimal("25"), Decimal("6.25"), Decimal("0.50")),
    "claude-sonnet-5-5": Price(Decimal("3"), Decimal("15"), Decimal("3.75"), Decimal("0.30")),
    "claude-haiku-5-5": Price(Decimal("1"), Decimal("5"), Decimal("1.25"), Decimal("0.10")),
}
ALLOWED_MODELS = frozenset(PRICES)

#: Conservative characters-per-token for pre-call estimates (real English is ~4).
CHARS_PER_TOKEN = 3


@dataclass(frozen=True)
class TokenUsage:
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0


def _round(value: Decimal) -> Decimal:
    return value.quantize(CENT_PRECISION, rounding=ROUND_HALF_UP)


def cost_of(model: str, usage: TokenUsage) -> Decimal:
    p = PRICES[model]
    total = (
        p.input * usage.input_tokens
        + p.output * usage.output_tokens
        + p.cache_write * usage.cache_write_tokens
        + p.cache_read * usage.cache_read_tokens
    ) / MTOK
    return _round(total)


def estimate_input_tokens(text_chars: int) -> int:
    return math.ceil(text_chars / CHARS_PER_TOKEN) + 50


def worst_case_cost(model: str, input_chars: int, max_tokens: int) -> Decimal:
    """Upper bound before a call: every input token uncached, output hits max_tokens."""
    return cost_of(model, TokenUsage(estimate_input_tokens(input_chars), max_tokens))
