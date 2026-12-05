"""Text normalisation for every input (M2 P1, plan task 4)."""

from __future__ import annotations

import re
import unicodedata


class InputRefusedError(Exception):
    """An input FORGE will not accept. ``str()`` is a short message safe to show the user."""


TextInputError = InputRefusedError

# C0/C1 controls except tab and newline, plus bidi overrides and zero-width characters that can
# hide text from a reader while a model still sees it. Kept as escapes in a raw string: literal
# bidi characters in source code are themselves a risk (bandit B613, "trojan source").
_INVISIBLE = re.compile(
    r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2064\u2066-\u2069\ufeff]"
)
_BLANK_LINES = re.compile(r"\n{3,}")
_TRAILING_SPACE = re.compile(r"[ \t]+\n")


def normalise(text: str) -> str:
    """NFC, Unix newlines, no control or invisible formatting characters, tidy blank lines."""
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = _INVISIBLE.sub("", text)
    text = _TRAILING_SPACE.sub("\n", text)
    return _BLANK_LINES.sub("\n\n", text).strip()


def decode_text(data: bytes) -> str:
    """Strict UTF-8 (BOM allowed). Binary files renamed to .txt/.md are refused."""
    if b"\x00" in data:
        raise InputRefusedError("That file is not a text file.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise InputRefusedError(
            "That file is not UTF-8 text. Save it as UTF-8 and try again."
        ) from exc
    return normalise(text)
