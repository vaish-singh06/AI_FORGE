"""Citation checker (D7, AC-M4.3, AC-M4.4): is the quote really in the cited paragraphs?

Plain code, no model, no network. Both sides are normalised the same way (Unicode NFC, curly
quotes and dashes folded to ASCII, non-breaking and other spaces folded, whitespace runs
collapsed; case is kept), with a map back to positions in the stored snapshot text so the
viewer can highlight the match.

Search order, first hit wins:

1. exact substring inside the cited paragraphs;
2. exact substring inside the paragraphs either side (a quote can cross a split, ADR-014 D11);
3. ``rapidfuzz.fuzz.partial_ratio_alignment`` over cited + neighbouring paragraphs, score ≥ 90,
   **and** the numbers in the quote equal the numbers in the matched text (a fuzzy match must
   never turn ₹499 into ₹399).

Anything else is unverified with a reason. A quote shorter than 20 or longer than 400 characters
is refused before searching (short quotes prove little; long ones copy too much, ADR-014 D17).
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from rapidfuzz import fuzz

from forge.contracts.research import QUOTE_MAX, QUOTE_MIN

THRESHOLD = 90.0
#: Code points folded before comparing: quotes, dashes and spaces to ASCII, invisible ones
#: dropped. Written as numbers so no look-alike character sits in the source.
_SINGLE = (0x2018, 0x2019, 0x201A, 0x201B, 0x2032)
_DOUBLE = (0x201C, 0x201D, 0x201E, 0x201F, 0x2033, 0x00AB, 0x00BB)
_DASH = (0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2015, 0x2212)
_SPACE = (0x00A0, 0x2007, 0x202F, 0x2009, 0x200A)
_DROP = (0x200B, 0x00AD, 0xFEFF)
_FOLD: dict[int, str] = {
    **dict.fromkeys(_SINGLE, "'"),
    **dict.fromkeys(_DOUBLE, '"'),
    **dict.fromkeys(_DASH, "-"),
    **dict.fromkeys(_SPACE, " "),
    **dict.fromkeys(_DROP, ""),
    0x2026: "...",
}


@dataclass(frozen=True)
class ParaSpan:
    n: int
    char_start: int
    char_end: int


@dataclass(frozen=True)
class CheckResult:
    verified: bool
    reason: str | None = None
    #: Match position in the snapshot text, end exclusive.
    start_char: int | None = None
    end_char: int | None = None
    score: int = 0


class Normalised:
    """``text`` normalised, with ``index[i]`` = position in the original of normalised char i."""

    def __init__(self, original: str, start: int = 0, end: int | None = None) -> None:
        chars: list[str] = []
        index: list[int] = []
        last_space = True  # drop leading whitespace
        stop = len(original) if end is None else end
        for pos in range(start, stop):
            folded = unicodedata.normalize("NFC", original[pos]).translate(_FOLD)
            for ch in folded:
                if ch.isspace():
                    if last_space:
                        continue
                    ch, last_space = " ", True
                else:
                    last_space = False
                chars.append(ch)
                index.append(pos)
        while chars and chars[-1] == " ":
            chars.pop()
            index.pop()
        self.text = "".join(chars)
        self.index = index

    def span(self, a: int, b: int) -> tuple[int, int]:
        """Original ``[start, end)`` for normalised ``[a, b)``."""
        return self.index[a], self.index[b - 1] + 1


_NUM = re.compile(r"\d+(?:[.,]\d+)*")


def _digits(text: str) -> list[str]:
    return _NUM.findall(text)


def normalise(text: str) -> str:
    return Normalised(text).text


def _region(paras: dict[int, ParaSpan], numbers: Sequence[int]) -> tuple[int, int] | None:
    found = [paras[n] for n in numbers if n in paras]
    if not found:
        return None
    return min(p.char_start for p in found), max(p.char_end for p in found)


def check_quote(
    quote: str, cited: Sequence[int], snapshot_text: str, paragraphs: Sequence[ParaSpan]
) -> CheckResult:
    """Check one quote against one snapshot. ``paragraphs`` are the snapshot's spans."""
    q = normalise(quote)
    if len(q) < QUOTE_MIN:
        return CheckResult(False, "quote_too_short")
    if len(q) > QUOTE_MAX:
        return CheckResult(False, "quote_too_long")
    by_n = {p.n: p for p in paragraphs}
    cited_span = _region(by_n, cited)
    if cited_span is None:
        return CheckResult(False, "paragraph_missing")
    neighbours = sorted({m for n in cited for m in (n - 1, n, n + 1)})
    wide_span = _region(by_n, neighbours) or cited_span

    for a, b in (cited_span, wide_span):
        region = Normalised(snapshot_text, a, b)
        at = region.text.find(q)
        if at != -1:
            start, end = region.span(at, at + len(q))
            return CheckResult(True, None, start, end, 100)

    region = Normalised(snapshot_text, *wide_span)
    if not region.text:
        return CheckResult(False, "quote_not_found")
    hit = fuzz.partial_ratio_alignment(q, region.text, score_cutoff=THRESHOLD)
    if hit is None or hit.dest_end <= hit.dest_start:
        return CheckResult(False, "quote_not_found")
    if _digits(q) != _digits(region.text[hit.dest_start : hit.dest_end]):
        # A near match that changes a number ("₹499" → "₹399") is not the same quote.
        return CheckResult(False, "quote_not_found")
    start, end = region.span(hit.dest_start, hit.dest_end)
    return CheckResult(True, None, start, end, int(hit.score))
