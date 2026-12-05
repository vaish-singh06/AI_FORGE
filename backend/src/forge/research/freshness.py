"""Freshness, confidence and the claim's shown status (D8, D9, D10; AC-M4.7).

All pure functions so the rules are tested without a database.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlsplit

TIME_SENSITIVE = frozenset({"pricing", "statistic"})
SHORT_MONTHS = 12
LONG_MONTHS = 36
_TIER_RANK = {"T1": 1, "T2": 2, "T3": 3, "T4": 4}


@dataclass(frozen=True)
class SourceFacts:
    """What the rules need to know about one of a claim's sources."""

    url: str
    tier: str
    published_at: date | None
    verified: bool


def months_between(earlier: date, later: date) -> int:
    """Whole months from ``earlier`` to ``later`` (a day short of a month does not count)."""
    months = (later.year - earlier.year) * 12 + (later.month - earlier.month)
    if later.day < earlier.day:
        months -= 1
    return months


def freshness(kind: str, published: date | None, today: date) -> tuple[bool, bool]:
    """``(stale, undated)``. Pricing and statistics go stale after 12 months, anything after 36.
    A claim without a date is flagged undated, never stale: dates are never invented."""
    if published is None:
        return False, True
    age = months_between(published, today)
    limit = SHORT_MONTHS if kind in TIME_SENSITIVE else LONG_MONTHS
    return age > limit or (age == limit and published.day < today.day), False


def domain(url: str) -> str:
    host = (urlsplit(url).hostname or "").lower().rstrip(".")
    return host.removeprefix("www.")


def best_tier(sources: Sequence[SourceFacts]) -> str:
    verified = [s.tier for s in sources if s.verified] or [s.tier for s in sources] or ["T4"]
    return min(verified, key=lambda t: _TIER_RANK.get(t, 4))


def confidence(sources: Sequence[SourceFacts]) -> str:
    """high: ≥ 2 independent verified domains with best tier T1/T2 · medium: one verified T1/T2
    source, or ≥ 2 verified T3 domains · low: everything else. Pages on one domain count once."""
    good: dict[str, int] = {}
    for s in sources:
        if s.verified:
            d = domain(s.url)
            good[d] = min(good.get(d, 4), _TIER_RANK.get(s.tier, 4))
    strong = [d for d, rank in good.items() if rank <= 2]
    t3 = [d for d, rank in good.items() if rank == 3]
    if len(strong) >= 2:
        return "high"
    if strong or len(t3) >= 2:
        return "medium"
    return "low"


def newest_date(sources: Sequence[SourceFacts]) -> date | None:
    """The claim's date: the newest verified source's date (the claim is as fresh as its best
    evidence); falls back to any source's date when none is verified."""
    dated = [s.published_at for s in sources if s.verified and s.published_at]
    dated = dated or [s.published_at for s in sources if s.published_at]
    return max(dated) if dated else None


def shown_status(*, verified: bool, contradicted: bool, stale: bool) -> str:
    """One primary status for lists and filters: unverified > contradicted > stale > verified."""
    if not verified:
        return "unverified"
    if contradicted:
        return "contradicted"
    if stale:
        return "stale"
    return "verified"
