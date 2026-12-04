# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6.0.2"]
# ///
"""Validate eval/ideas.yaml against the evaluation protocol (ADR-006).

Run:  uv run eval/scripts/validate_ideas.py [path]
Exit code 0 when valid, 1 with a list of problems otherwise.
"""

from __future__ import annotations

import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import yaml

REQUIRED = {
    "id": str,
    "title": str,
    "idea_text": str,
    "difficulty": str,
    "domain": str,
    "expected_services": list,
    "already_exists": bool,
    "split": str,
    "notes": str,
}
DIFFICULTIES = {"S", "M", "L"}
SPLITS = {"dev", "held-out"}
MIN_IDEAS, DEV_COUNT, HELD_OUT_COUNT = 15, 5, 10
MIN_PER_DIFFICULTY, MIN_DOMAINS, MIN_ALREADY_EXISTS = 3, 5, 2


def validate(ideas: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(ideas, list):
        return ["top level must be a list of ideas"]
    for i, idea in enumerate(ideas):
        where = f"idea #{i + 1}"
        if not isinstance(idea, dict):
            errors.append(f"{where}: must be a mapping")
            continue
        where = idea.get("id", where)
        missing = REQUIRED.keys() - idea.keys()
        extra = idea.keys() - REQUIRED.keys()
        if missing:
            errors.append(f"{where}: missing fields {sorted(missing)}")
        if extra:
            errors.append(f"{where}: unknown fields {sorted(extra)}")
        for field, kind in REQUIRED.items():
            if field in idea and not isinstance(idea[field], kind):
                errors.append(f"{where}: {field} must be {kind.__name__}")
        if not re.fullmatch(r"idea-\d{2}", str(idea.get("id", ""))):
            errors.append(f"{where}: id must look like idea-01")
        if idea.get("difficulty") not in DIFFICULTIES:
            errors.append(f"{where}: difficulty must be one of {sorted(DIFFICULTIES)}")
        if idea.get("split") not in SPLITS:
            errors.append(f"{where}: split must be one of {sorted(SPLITS)}")
        text = str(idea.get("idea_text", "")).strip()
        if len(text) < 20:
            errors.append(f"{where}: idea_text is too short")
    if errors:
        return errors

    ids = Counter(idea["id"] for idea in ideas)
    errors += [f"duplicate id {i}" for i, n in ids.items() if n > 1]
    split = Counter(idea["split"] for idea in ideas)
    difficulty = Counter(idea["difficulty"] for idea in ideas)
    if len(ideas) < MIN_IDEAS:
        errors.append(f"need at least {MIN_IDEAS} ideas, found {len(ideas)}")
    if split["dev"] != DEV_COUNT:
        errors.append(f"need exactly {DEV_COUNT} dev ideas, found {split['dev']}")
    if split["held-out"] != HELD_OUT_COUNT:
        errors.append(f"need exactly {HELD_OUT_COUNT} held-out ideas, found {split['held-out']}")
    for d in sorted(DIFFICULTIES):
        if difficulty[d] < MIN_PER_DIFFICULTY:
            errors.append(f"need at least {MIN_PER_DIFFICULTY} {d} ideas, found {difficulty[d]}")
    domains = {idea["domain"] for idea in ideas}
    if len(domains) < MIN_DOMAINS:
        errors.append(f"need at least {MIN_DOMAINS} domains, found {len(domains)}")
    if sum(idea["already_exists"] for idea in ideas) < MIN_ALREADY_EXISTS:
        errors.append(f"need at least {MIN_ALREADY_EXISTS} ideas that already exist")
    if not any("vague" in idea["notes"].lower() for idea in ideas):
        errors.append("need at least 1 deliberately vague idea (say 'vague' in its notes)")
    return errors


def main(argv: list[str]) -> int:
    path = Path(argv[1]) if len(argv) > 1 else Path(__file__).resolve().parents[1] / "ideas.yaml"
    ideas = yaml.safe_load(path.read_text(encoding="utf-8"))
    errors = validate(ideas)
    if errors:
        print(f"{path}: INVALID")
        for e in errors:
            print(f"  - {e}")
        return 1
    split = Counter(i["split"] for i in ideas)
    diff = Counter(i["difficulty"] for i in ideas)
    print(
        f"{path.name}: OK — {len(ideas)} ideas, dev {split['dev']}, held-out {split['held-out']}, "
        f"S/M/L {diff['S']}/{diff['M']}/{diff['L']}, {len({i['domain'] for i in ideas})} domains, "
        f"{sum(i['already_exists'] for i in ideas)} already exist"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
