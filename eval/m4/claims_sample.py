"""M4 P7 / G2: draw a random sample of verified claims for two raters and score their answers.

    uv run --project backend python eval/m4/claims_sample.py sample --run <run-id> [--n 30]
    uv run --project backend python eval/m4/claims_sample.py score rater1.csv rater2.csv

``sample`` writes ``eval/m4/runs/sample-<run>.csv`` (claim id, claim, quote, url, empty
``supported`` column). Raters read the quote and write ``yes`` (the quote supports the claim),
``partly`` or ``no``; they do not see the other rater or the checker's result. ``score`` prints
the supported share per rater, the agreement and Cohen's kappa. G2 passes at ≥ 90% supported
(both raters). The page text is public web text; nothing private is written to the sheet.
"""

from __future__ import annotations

import argparse
import csv
import os
import random
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parent))
from research import Api, all_claims

OUT = Path(__file__).parent / "runs"
ANSWERS = {"yes", "partly", "no"}


def sample(run_id: str, n: int, seed: int, base: str) -> Path:
    api = Api(base)
    api.login(os.environ["E2E_EMAIL"], os.environ["E2E_PASSWORD"])
    verified = [c for c in all_claims(api, run_id) if c["status"] != "unverified"]
    picked = random.Random(seed).sample(verified, min(n, len(verified)))  # noqa: S311
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"sample-{run_id[:8]}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "claim", "quote", "url", "supported"])
        for c in picked:
            s = c["sources"][0]
            w.writerow([c["id"], c["statement"], s["cited_text"], s["url"], ""])
    return path


def read(path: Path) -> dict[str, str]:
    with path.open(newline="", encoding="utf-8") as f:
        rows: list[dict[str, Any]] = list(csv.DictReader(f))
    out = {r["claim_id"]: r["supported"].strip().lower() for r in rows}
    bad = {k: v for k, v in out.items() if v not in ANSWERS}
    if bad:
        raise SystemExit(f"{path.name}: {len(bad)} rows without yes / partly / no")
    return out


def kappa(a: list[str], b: list[str]) -> float:
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    expected = sum((a.count(k) / n) * (b.count(k) / n) for k in ANSWERS)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def score(p1: Path, p2: Path) -> dict[str, Any]:
    r1, r2 = read(p1), read(p2)
    ids = sorted(set(r1) & set(r2))
    a, b = [r1[i] for i in ids], [r2[i] for i in ids]
    share = lambda xs: round(100 * xs.count("yes") / len(xs), 1)  # noqa: E731
    result = {
        "claims": len(ids),
        "rater1_supported_pct": share(a),
        "rater2_supported_pct": share(b),
        "agreement_pct": round(100 * sum(x == y for x, y in zip(a, b, strict=True)) / len(ids), 1),
        "kappa": round(kappa(a, b), 2),
    }
    result["g2_pass"] = min(result["rater1_supported_pct"], result["rater2_supported_pct"]) >= 90
    return result


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("--run", required=True)
    s.add_argument("--n", type=int, default=30)
    s.add_argument("--seed", type=int, default=4)
    s.add_argument("--base", default=os.environ.get("E2E_BASE_URL", "http://localhost:5173"))
    c = sub.add_parser("score")
    c.add_argument("rater1", type=Path)
    c.add_argument("rater2", type=Path)
    args = ap.parse_args()
    if args.cmd == "sample":
        print(sample(args.run, args.n, args.seed, args.base))
        return 0
    result = score(args.rater1, args.rater2)
    print(result)
    return 0 if result["g2_pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
