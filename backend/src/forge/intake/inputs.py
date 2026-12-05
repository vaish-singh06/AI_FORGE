"""Input limits (D4) and the shared token cap (M2 P1, plan task 4). Pure functions, no I/O."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

TEXT_MIN_CHARS = 20
TEXT_MAX_CHARS = 20_000
MAX_LINKS = 5
MAX_FILES = 3
FILE_MAX_BYTES = 10 * 1024 * 1024
#: Per-request ceiling for the upload endpoint (D13); the 1 MB limit applies everywhere else.
UPLOAD_BODY_MAX_BYTES = 32 * 1024 * 1024
#: Text kept per link or file before the shared cap; stops one page from filling the table.
STORED_TEXT_MAX_CHARS = 200_000
TOKEN_CAP = 30_000
CHARS_PER_TOKEN = 4
FILE_TYPES = {".pdf": "application/pdf", ".md": "text/markdown", ".txt": "text/plain"}
#: Order in which inputs use the token budget: the user's own words first.
KIND_ORDER = {"text": 0, "file": 1, "link": 2}

_UNSAFE_NAME = re.compile(r"[\x00-\x1f\x7f/\\]")


def estimate_tokens(text: str) -> int:
    return math.ceil(len(text) / CHARS_PER_TOKEN)


def display_name(filename: str | None, fallback: str = "file") -> str:
    """A file name for display only: no directories, no control characters, max 200 chars."""
    name = (filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_NAME.sub("", name).strip().lstrip(".")
    return (name or fallback)[:200]


def file_extension(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot > 0 else ""


class HasText(Protocol):
    @property
    def kind(self) -> str: ...
    @property
    def text(self) -> str: ...


@dataclass(frozen=True)
class Share:
    """How much of one input fits in the budget."""

    index: int  # position in the list given to ``apportion``
    tokens: int
    included_tokens: int
    included_chars: int

    @property
    def truncated(self) -> bool:
        return self.included_tokens < self.tokens

    @property
    def dropped_tokens(self) -> int:
        return self.tokens - self.included_tokens


def apportion(items: Sequence[HasText], cap: int = TOKEN_CAP) -> list[Share]:
    """Split the token budget in KIND_ORDER, then list order (callers pass creation order).

    Returns one Share per item, in the original order.
    """
    order = sorted(range(len(items)), key=lambda i: (KIND_ORDER[items[i].kind], i))
    remaining = cap
    shares: dict[int, Share] = {}
    for i in order:
        text = items[i].text
        tokens = estimate_tokens(text)
        if tokens <= remaining:
            shares[i] = Share(i, tokens, tokens, len(text))
            remaining -= tokens
        else:
            chars = remaining * CHARS_PER_TOKEN
            shares[i] = Share(i, tokens, remaining, chars)
            remaining = 0
    return [shares[i] for i in range(len(items))]
