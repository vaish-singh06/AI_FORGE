"""M3 P6 (AC-P6.2): side-by-side sheet for two people to judge "clean main text", and scoring.

Build the sheet (no network; reads saved pages):

    uv run --project backend python eval/m3/extraction.py sheet [--pages DIR] [--out STEM]

writes ``<stem>.html`` (for each page: what a reader sees on the page | what FORGE extracted,
plus tier, date and status) and ``<stem>-ratings.csv`` with empty ``rater_1`` / ``rater_2``
columns. Each rater opens the HTML and, per page, writes ``y`` if the right column is the clean
main text (article/answer/pricing kept, menus, ads, cookie banners, footers and comments gone,
nothing important missing) or ``n`` otherwise; pages FORGE marks unavailable are rated ``y`` if
the reason is right. Raters work independently.

Score:

    uv run --project backend python eval/m3/extraction.py score <stem>-ratings.csv

prints the share judged clean per rater, the share both call clean (AC-P6.2 target >= 90%), and
agreement (% equal, Cohen's kappa).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import html
import sys
from datetime import date
from pathlib import Path
from typing import Any

import lxml.html
import yaml

from forge.retrieval.extract import extract_research_page
from forge.retrieval.fetch import FetchResult
from forge.retrieval.tiers import load_tiers

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PAGES = ROOT / "backend" / "tests" / "fixtures" / "pages"
RUNS = Path(__file__).resolve().parent / "runs"
TARGET = 0.90


def reader_view(raw: str) -> str:
    """Roughly what a person sees: body text without scripts, styles and hidden parts."""
    root = lxml.html.document_fromstring(raw)
    for el in list(root.iter("script", "style", "noscript", "template", "head")):
        el.drop_tree()
    lines = [" ".join(t.split()) for t in root.text_content().splitlines()]
    return "\n".join(line for line in lines if line)


async def build(pages: Path) -> list[dict[str, Any]]:
    expected = yaml.safe_load((pages / "expected.yaml").read_text(encoding="utf-8"))
    tiers = load_tiers()
    rows = []
    for pid in sorted(expected):
        exp = expected[pid]
        raw = (pages / f"{pid}.html").read_bytes()
        result = FetchResult(url=exp["url"], media_type="text/html", body=raw, redirects=())
        page = await extract_research_page(result)
        tier, rule = tiers.classify(exp["url"])
        rows.append(
            {
                "id": pid,
                "kind": exp.get("kind", ""),
                "url": exp["url"],
                "tier": f"{tier} ({rule})",
                "date": page.published_at.isoformat() if page.published_at else "unknown",
                "date_source": page.date_source,
                "status": "ok" if page.text else f"unavailable: {page.reason}",
                "reader": reader_view(raw.decode("utf-8", errors="replace"))[:6000],
                "extracted": page.text,
            }
        )
    return rows


def write_sheet(rows: list[dict[str, Any]], stem: Path) -> None:
    esc = html.escape
    cards = []
    for r in rows:
        cards.append(
            f"<section><h2>{esc(r['id'])} <small>{esc(r['kind'])}</small></h2>"
            f"<p><code>{esc(r['url'])}</code> · tier {esc(r['tier'])} · date {esc(r['date'])}"
            f" ({esc(r['date_source'])}) · <strong>{esc(r['status'])}</strong></p>"
            "<div class='cols'><div><h3>On the page</h3>"
            f"<pre>{esc(r['reader'])}</pre></div><div><h3>Extracted by FORGE</h3>"
            f"<pre>{esc(r['extracted']) or '(no text)'}</pre></div></div></section>"
        )
    page = (
        "<!doctype html><html lang='en'><head><meta charset='utf-8'>"
        "<title>M3 extraction sheet</title><style>body{font:14px system-ui;margin:2rem}"
        ".cols{display:grid;grid-template-columns:1fr 1fr;gap:1rem}pre{white-space:pre-wrap;"
        "background:#f6f6f6;padding:.5rem;max-height:30rem;overflow:auto}"
        "section{border-top:2px solid #333;padding-top:1rem;margin-top:2rem}</style></head>"
        f"<body><h1>M3 extraction sheet ({len(rows)} pages, {date.today()})</h1>"
        "<p>For each page write y/n in your column of the ratings CSV: is the right column the "
        "clean main text? See eval/m3/extraction.py for the rule.</p>"
        + "".join(cards)
        + "</body></html>\n"
    )
    stem.parent.mkdir(parents=True, exist_ok=True)
    stem.with_suffix(".html").write_text(page, encoding="utf-8")
    with stem.with_name(stem.name + "-ratings.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["page_id", "kind", "status", "rater_1", "rater_2", "notes"])
        for r in rows:
            w.writerow([r["id"], r["kind"], r["status"], "", "", ""])


def kappa(a: list[bool], b: list[bool]) -> float:
    n = len(a)
    observed = sum(x == y for x, y in zip(a, b, strict=True)) / n
    pa, pb = sum(a) / n, sum(b) / n
    expected = pa * pb + (1 - pa) * (1 - pb)
    return 1.0 if expected == 1 else (observed - expected) / (1 - expected)


def score(path: Path) -> int:
    with path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    rated = [r for r in rows if r["rater_1"].strip() and r["rater_2"].strip()]
    if not rated:
        print("No rows rated by both raters yet.")
        return 1
    one = [r["rater_1"].strip().lower() == "y" for r in rated]
    two = [r["rater_2"].strip().lower() == "y" for r in rated]
    both = [x and y for x, y in zip(one, two, strict=True)]
    n = len(rated)
    print(f"pages rated by both: {n} of {len(rows)}")
    print(f"rater 1 clean: {sum(one) / n:.0%}   rater 2 clean: {sum(two) / n:.0%}")
    print(f"both say clean: {sum(both) / n:.0%} (target {TARGET:.0%})")
    agree = sum(x == y for x, y in zip(one, two, strict=True)) / n
    print(f"agreement: {agree:.0%}, Cohen's kappa {kappa(one, two):.2f}")
    for r, ok in zip(rated, both, strict=True):
        if not ok:
            print(f"  not clean: {r['page_id']} {r['notes']}".rstrip())
    return 0 if sum(both) / n >= TARGET and n == len(rows) else 2


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sheet")
    s.add_argument("--pages", type=Path, default=DEFAULT_PAGES)
    s.add_argument("--out", type=Path, default=RUNS / f"{date.today()}-extraction")
    c = sub.add_parser("score")
    c.add_argument("ratings", type=Path)
    args = ap.parse_args()
    if args.cmd == "sheet":
        rows = asyncio.run(build(args.pages))
        write_sheet(rows, args.out)
        print(f"wrote {args.out}.html and {args.out.name}-ratings.csv ({len(rows)} pages)")
        return 0
    return score(args.ratings)


if __name__ == "__main__":
    sys.exit(main())
