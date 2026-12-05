"""M2 P5 (AC-P5.1): score a rated question sheet and flag possible duplicate questions.

    uv run --project backend python eval/m2/score.py eval/m2/runs/<date>-<model>

reads ``<stem>.json`` (from questions.py) and ``<stem>-ratings.csv`` (filled in by two raters,
``y`` = useful, ``n`` = not useful; see rate.md) and prints:

- usefulness per rater and combined (a question counts as useful only if both raters say so);
- agreement between raters (% equal and Cohen's kappa);
- the duplicate check (AC-M2.5): questions whose key terms already appear in the idea text, and
  near-identical questions within one idea. These are flags for human review, not verdicts.
"""

from __future__ import annotations

import csv
import json
import re
import sys
from collections.abc import Iterable
from pathlib import Path
from typing import Any

STOPWORDS = frozenset(
    """
    a an and are be by can do does for from have how if in is it its of on or should
    that the their them there they this to was what when where which who will with would
    you your need needs want app users user like any each also more most much only other
    such than then these those very just about into over some
    """.split()
)
#: Share of a question's key terms found in the idea text above which it is flagged.
ALREADY_ANSWERED = 0.6
NEAR_IDENTICAL = 0.8


def key_terms(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return {w for w in words if len(w) >= 4 and w not in STOPWORDS}


def overlap(a: set[str], b: set[str]) -> float:
    return len(a & b) / len(a) if a else 0.0


def duplicate_flags(idea_text: str, questions: list[dict[str, Any]]) -> list[str]:
    flags: list[str] = []
    idea = key_terms(idea_text)
    terms = [(q["id"], key_terms(q["text"])) for q in questions]
    for qid, t in terms:
        share = overlap(t, idea)
        if len(t) >= 2 and share >= ALREADY_ANSWERED:
            flags.append(
                f"{qid}: {share:.0%} of its key terms are in the idea text "
                f"({', '.join(sorted(t & idea))}); may already be answered"
            )
    for i, (qa, ta) in enumerate(terms):
        for qb, tb in terms[i + 1 :]:
            if ta and tb and len(ta & tb) / len(ta | tb) >= NEAR_IDENTICAL:
                flags.append(f"{qb}: nearly the same as {qa}")
    return flags


def _yes(value: str) -> bool | None:
    v = value.strip().lower()
    if v in {"y", "yes", "1", "useful"}:
        return True
    if v in {"n", "no", "0", "not useful"}:
        return False
    return None


def kappa(pairs: Iterable[tuple[bool, bool]]) -> float | None:
    data = list(pairs)
    if not data:
        return None
    n = len(data)
    agree = sum(a == b for a, b in data) / n
    p1 = sum(a for a, _ in data) / n
    p2 = sum(b for _, b in data) / n
    expected = p1 * p2 + (1 - p1) * (1 - p2)
    return 1.0 if expected == 1 else (agree - expected) / (1 - expected)


def score(rows: list[dict[str, str]]) -> dict[str, Any]:
    r1 = [_yes(r.get("rater_1", "")) for r in rows]
    r2 = [_yes(r.get("rater_2", "")) for r in rows]
    both = [(a, b) for a, b in zip(r1, r2, strict=True) if a is not None and b is not None]

    def pct(values: list[bool | None]) -> float | None:
        rated = [v for v in values if v is not None]
        return sum(rated) / len(rated) if rated else None

    return {
        "questions": len(rows),
        "rated_by_both": len(both),
        "useful_rater_1": pct(r1),
        "useful_rater_2": pct(r2),
        "useful_combined": (sum(a and b for a, b in both) / len(both)) if both else None,
        "agreement": (sum(a == b for a, b in both) / len(both)) if both else None,
        "kappa": kappa(both),
        "unrated": sum(a is None or b is None for a, b in zip(r1, r2, strict=True)),
    }


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.0%}" if v <= 1 else f"{v:.2f}"


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        raise SystemExit("usage: score.py eval/m2/runs/<date>-<model>")
    stem = Path(args[0])
    data = json.loads(stem.with_suffix(".json").read_text())
    ideas = {
        i["id"]: i
        for i in __import__("yaml").safe_load(
            (Path(__file__).parents[1] / "ideas.yaml").read_text()
        )
    }
    with Path(f"{stem}-ratings.csv").open(newline="") as f:
        rows = list(csv.DictReader(f))
    s = score(rows)
    print(f"Model: {data['model']}")
    failed = [r["idea"] for r in data["results"] if "error" in r]
    print(f"Ideas: {len(data['results'])}, failed: {len(failed)} {failed if failed else ''}")
    print(
        f"Questions: {s['questions']}, rated by both: {s['rated_by_both']}, unrated: {s['unrated']}"
    )
    print(
        f"Useful: rater 1 {_fmt(s['useful_rater_1'])}, rater 2 {_fmt(s['useful_rater_2'])}, "
        f"combined {_fmt(s['useful_combined'])} (target ≥ 80%)"
    )
    k = s["kappa"]
    print(f"Agreement: {_fmt(s['agreement'])}, Cohen's kappa {'n/a' if k is None else f'{k:.2f}'}")
    print("\nDuplicate check (flags for review):")
    total = 0
    for r in data["results"]:
        if "questions" not in r:
            continue
        for flag in duplicate_flags(ideas[r["idea"]]["idea_text"], r["questions"]):
            print(f"  {r['idea']} {flag}")
            total += 1
    print(f"  {total} flag(s)" if total else "  none")
    return 0


if __name__ == "__main__":
    sys.exit(main())
