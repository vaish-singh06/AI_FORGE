"""Text similarity for deduplication (D11) and the rule-based contradiction pass (D12).

Pure functions over claim statements. Numbers matter: "₹499 per month" and "₹599 per month"
look almost identical as text, but they are a contradiction, never a duplicate.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from rapidfuzz import fuzz

from forge.research.checker import normalise

MERGE_AT = 92.0
BORDERLINE_AT = 80.0
SUBJECT_AT = 85.0

#: Number with optional thousands separators and decimals, then an optional scale word.
_NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:[,\s]\d{3})+|\d+)(?:\.(\d+))?\s*"
    r"(k|m|mn|million|billion|bn|lakh|lakhs|crore|crores|%|percent)?(?![\w])",
    re.IGNORECASE,
)
_SCALE = {
    "k": 1_000, "m": 1_000_000, "mn": 1_000_000, "million": 1_000_000,
    "billion": 1_000_000_000, "bn": 1_000_000_000, "lakh": 100_000, "lakhs": 100_000,
    "crore": 10_000_000, "crores": 10_000_000,
}  # fmt: skip
_CURRENCY = re.compile(r"(₹|\$|€|£|\b(?:rs\.?|inr|usd|eur|gbp)\b)", re.IGNORECASE)
_CURRENCY_NAME = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "$": "USD", "usd": "USD",
                  "€": "EUR", "eur": "EUR", "£": "GBP", "gbp": "GBP"}  # fmt: skip
_WORD = re.compile(r"[a-z0-9]+")
_STOP = frozenset(
    {
        "a", "an", "the", "of", "for", "to", "in", "on", "at", "by", "with", "and", "or", "is",
        "are", "was", "were", "be", "has", "have", "had", "its", "it", "this", "that", "per",
        "each", "costs", "cost", "priced", "price", "charges", "charge", "about", "around",
        "over", "under", "than", "as", "from",
    }
)  # fmt: skip


def numbers(text: str) -> frozenset[Decimal]:
    """Every number in ``text``, scaled (``50M`` → 50,000,000; ``2 lakh`` → 200,000)."""
    out: set[Decimal] = set()
    for m in _NUMBER.finditer(text):
        whole = re.sub(r"[,\s]", "", m.group(1))
        frac = m.group(2) or ""
        try:
            value = Decimal(f"{whole}.{frac}" if frac else whole)
        except InvalidOperation:  # pragma: no cover - the pattern only matches digits
            continue
        scale = (m.group(3) or "").lower()
        out.add(value * _SCALE.get(scale, 1))
    return frozenset(out)


def currencies(text: str) -> frozenset[str]:
    return frozenset(_CURRENCY_NAME.get(c.lower(), c.upper()) for c in _CURRENCY.findall(text))


_PERIOD = re.compile(r"\b(day|week|month|quarter|year|annum|transaction|user|message)s?\b")
_MARK = "\x00"


def subject(text: str) -> str:
    """What a number is about: the words before the first number or currency, without filler
    words ("SplitEasy Pro costs ₹499 per month" → "spliteasy pro"). Falls back to the whole
    statement without numbers when fewer than two words come first."""
    t = normalise(text).lower()
    marked = _NUMBER.sub(_MARK, _CURRENCY.sub(_MARK, t))
    head = [w for w in _WORD.findall(marked.split(_MARK, 1)[0]) if w not in _STOP]
    if len(head) >= 2:
        return " ".join(head)
    return " ".join(w for w in _WORD.findall(marked.replace(_MARK, " ")) if w not in _STOP)


def periods(text: str) -> frozenset[str]:
    """Billing or counting periods mentioned ("per month", "a year", "per transaction")."""
    return frozenset(m.group(1).replace("annum", "year") for m in _PERIOD.finditer(text.lower()))


def canonical(text: str) -> str:
    """Lower case, numbers written out (``50M`` → ``50000000``), currencies by code, filler
    words dropped and a plural ``s`` removed, so wording differences weigh less than facts."""
    t = normalise(text).lower()
    t = _CURRENCY.sub(lambda m: " " + _CURRENCY_NAME.get(m.group(0).lower(), "").lower() + " ", t)
    t = _NUMBER.sub(lambda m: " " + " ".join(_fmt(n) for n in numbers(m.group(0))) + " ", t)
    words = [w for w in _WORD.findall(t) if w not in _STOP]
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in words)


def statement_score(a: str, b: str) -> float:
    return float(fuzz.token_set_ratio(canonical(a), canonical(b)))


@dataclass(frozen=True)
class Item:
    """A claim as similarity sees it."""

    key: str
    kind: str
    mission: str
    statement: str


def duplicate_pairs(items: Sequence[Item]) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """``(merge, borderline)`` pairs of keys. Only claims of the same kind are compared, and
    claims whose numbers differ are never duplicates."""
    merge: list[tuple[str, str]] = []
    borderline: list[tuple[str, str]] = []
    by_kind: dict[str, list[Item]] = {}
    for it in items:
        by_kind.setdefault(it.kind, []).append(it)
    for group in by_kind.values():
        nums = {it.key: numbers(it.statement) for it in group}
        for a, b in itertools.combinations(group, 2):
            if nums[a.key] != nums[b.key]:
                continue
            score = statement_score(a.statement, b.statement)
            if score >= MERGE_AT:
                merge.append((a.key, b.key))
            elif score >= BORDERLINE_AT:
                borderline.append((a.key, b.key))
    return merge, borderline


def rule_conflicts(items: Sequence[Item]) -> list[tuple[str, str, str]]:
    """Pricing/statistic claims about the same subject with different numbers (D12 pass 1).
    Returns ``(key_a, key_b, reason)``. Same numbers, or numbers in different currencies, are
    not a conflict."""
    out: list[tuple[str, str, str]] = []
    pool = [it for it in items if it.kind in {"pricing", "statistic"}]
    facts = {it.key: (subject(it.statement), numbers(it.statement), currencies(it.statement),
                      periods(it.statement)) for it in pool}  # fmt: skip
    for a, b in itertools.combinations(pool, 2):
        sa, na, ca, pa = facts[a.key]
        sb, nb, cb, pb = facts[b.key]
        if not na or not nb or na == nb or (ca and cb and ca != cb) or (pa and pb and pa != pb):
            continue
        if a.kind != b.kind or not sa or not sb:
            continue
        if fuzz.token_sort_ratio(sa, sb) >= SUBJECT_AT:
            shown_a = ", ".join(_fmt(n) for n in sorted(na))
            shown_b = ", ".join(_fmt(n) for n in sorted(nb))
            out.append((a.key, b.key, f"Different numbers for the same {a.kind}: "
                                      f"{shown_a} vs {shown_b}"[:300]))  # fmt: skip
    return out


def _fmt(n: Decimal) -> str:
    return f"{n.normalize():f}"
