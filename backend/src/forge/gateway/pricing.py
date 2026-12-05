"""Cost maths. Money is Decimal, in USD; prices are USD per million tokens.

Which price applies is decided per run (ADR-012): a known catalogue price
(``gateway/providers/catalog.py``) or one the user entered when starting the run.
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


def cost_of(p: Price, usage: TokenUsage) -> Decimal:
    total = (
        p.input * usage.input_tokens
        + p.output * usage.output_tokens
        + p.cache_write * usage.cache_write_tokens
        + p.cache_read * usage.cache_read_tokens
    ) / MTOK
    return _round(total)


def estimate_input_tokens(text_chars: int) -> int:
    return math.ceil(text_chars / CHARS_PER_TOKEN) + 50


def worst_case_cost(price: Price, input_chars: int, max_tokens: int) -> Decimal:
    """Upper bound before a call: every input token uncached, output hits max_tokens."""
    return cost_of(price, TokenUsage(estimate_input_tokens(input_chars), max_tokens))
