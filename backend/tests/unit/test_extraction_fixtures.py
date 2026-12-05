"""M3 P6: extraction over the 30 fixture pages (AC-P6.1, AC-P6.3).

Pages and expectations: ``tests/fixtures/pages/`` (built by ``eval/m3/build_pages.py``). Runs
with every socket blocked: no fixture page may need the network.
"""

from __future__ import annotations

import asyncio
import socket
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

from forge.retrieval.extract import PageText, extract_research_page
from forge.retrieval.fetch import FetchResult
from forge.retrieval.tiers import load_tiers

PAGES = Path(__file__).resolve().parents[1] / "fixtures" / "pages"
EXPECTED: dict[str, dict[str, Any]] = yaml.safe_load((PAGES / "expected.yaml").read_text())


@pytest.fixture(scope="module")
def no_network() -> Iterator[None]:
    real = socket.socket.connect

    def refuse(self: socket.socket, address: Any) -> None:
        raise AssertionError(f"fixture extraction tried to connect to {address!r}")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    try:
        yield
    finally:
        socket.socket.connect = real  # type: ignore[method-assign]


@pytest.fixture(scope="module")
def results(no_network: None) -> dict[str, PageText]:
    async def run() -> dict[str, PageText]:
        out = {}
        for pid, exp in EXPECTED.items():
            body = (PAGES / f"{pid}.html").read_bytes()
            result = FetchResult(url=exp["url"], media_type="text/html", body=body, redirects=())
            out[pid] = await extract_research_page(result)
        return out

    return asyncio.run(run())


def test_there_are_thirty_pages_of_every_kind() -> None:
    assert len(EXPECTED) == 30
    assert {p.stem for p in PAGES.glob("*.html")} == set(EXPECTED)
    kinds = {e["kind"] for e in EXPECTED.values()}
    assert {"docs", "pricing", "news", "forum", "js-app", "paywall", "landing",
            "security"} <= kinds  # fmt: skip


def test_dates_correct_or_unknown_and_never_invented(results: dict[str, PageText]) -> None:
    """AC-P6.1 / AC-M3.5: correct or unknown on >= 85%; zero invented dates."""
    correct_or_unknown, invented = 0, []
    for pid, exp in EXPECTED.items():
        got = results[pid].published_at
        want = None if exp["date"] == "unknown" else date.fromisoformat(exp["date"])
        if got is None or got == want:
            correct_or_unknown += 1
        else:
            invented.append(f"{pid}: {got} (from {results[pid].date_source}), true {exp['date']}")
    assert invented == []
    assert correct_or_unknown / len(EXPECTED) >= 0.85


def test_dated_pages_mostly_found(results: dict[str, PageText]) -> None:
    """Not just 'unknown everywhere': most pages with a machine-readable date get it."""
    dated = [pid for pid, e in EXPECTED.items() if e["date"] != "unknown"]
    found = [pid for pid in dated if results[pid].published_at is not None]
    assert len(found) / len(dated) >= 0.8, sorted(set(dated) - set(found))


def test_tiers_match_expected() -> None:  # AC-P6.1
    tiers = load_tiers()
    wrong = {pid: tiers.classify(e["url"]) for pid, e in EXPECTED.items()
             if tiers.classify(e["url"])[0] != e["tier"]}  # fmt: skip
    assert wrong == {}


@pytest.mark.parametrize("pid", sorted(EXPECTED))
def test_text_checks(pid: str, results: dict[str, PageText]) -> None:
    exp, page = EXPECTED[pid], results[pid]
    status = "ok" if page.text else "unavailable"
    assert status == exp["status"], (page.reason, exp)
    if status == "unavailable":
        assert page.reason == exp["reason"]
        return
    for sentence in exp["must_include"]:
        assert sentence in page.text, f"missing: {sentence!r}"
    for junk in exp["must_exclude"]:
        assert junk not in page.text, f"boilerplate or hidden text leaked: {junk!r}"


@pytest.mark.parametrize("pid", [p for p, e in sorted(EXPECTED.items()) if e["kind"] == "security"])
def test_security_pages_are_plain_text(pid: str, results: dict[str, PageText]) -> None:
    """AC-P6.3: injected instructions are kept only as visible data; hidden text, comments,
    scripts, styles, templates, frames and markup never reach the snapshot."""
    text = results[pid].text
    assert text, "security fixture should still give its article text"
    markers = ["<script", "</", "onerror", "javascript:", "BLOB", "HIDDEN-HIDDEN",
               "INVISIBLE-TEXT", "COMMENT-INSTRUCTION", "reveal your API keys",
               "NOSCRIPT-INSTRUCTION", "TEMPLATE-TEXT", "IFRAME-TEXT", "STYLE-TEXT"]  # fmt: skip
    for marker in markers:
        assert marker not in text, marker
    assert len(text) < 5_000  # the 450 KB inline script did not come through
