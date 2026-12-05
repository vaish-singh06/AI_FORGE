"""M3 P3 units: URL normalisation, paragraph splitting (AC-P3.4), hash ids (AC-P3.2), recording."""

from __future__ import annotations

import itertools
import random
from datetime import date
from pathlib import Path

import pytest

from forge.retrieval.extract import PageText
from forge.retrieval.pages import PageOutcome
from forge.retrieval.store import (
    MAX_PARAGRAPH,
    BadURLError,
    Recording,
    ReplayPages,
    normalise_url,
    split_paragraphs,
)
from forge.retrieval.text import normalise, sha256_text


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://Example.com/a?b=2&a=1", "https://example.com/a?a=1&b=2"),
        ("https://example.com:443/a#top", "https://example.com/a"),
        ("http://example.com:80", "http://example.com/"),
        ("https://example.com/a?utm_source=x&utm_medium=y&id=3", "https://example.com/a?id=3"),
        ("https://example.com/a?gclid=1&fbclid=2", "https://example.com/a"),
        ("https://example.com:8443/a", "https://example.com:8443/a"),
        ("https://example.com./a/", "https://example.com/a/"),
        ("https://[2606:2800::1]/x", "https://[2606:2800::1]/x"),
    ],
)
def test_normalise_url(url: str, expected: str) -> None:
    assert normalise_url(url) == expected


@pytest.mark.parametrize(
    "url",
    ["file:///etc/passwd", "ftp://x.example/", "https://", "https://u:p@x.example/",
     "https://x.example:99999/", "https://x.example/" + "a" * 2100, "javascript:alert(1)"],
)  # fmt: skip
def test_bad_urls_are_rejected(url: str) -> None:
    with pytest.raises(BadURLError):
        normalise_url(url)


def _random_text(rng: random.Random) -> str:
    words = ["invoice", "tool", "free", "café", "naïve", "表", "export", "tax.", "-", "*", "end!"]
    paras = []
    for _ in range(rng.randint(1, 12)):
        lines = [
            ("## Heading " if rng.random() < 0.15 else "")
            + " ".join(
                rng.choice(words) for _ in range(rng.randint(1, 25 if rng.random() < 0.8 else 400))
            )
            for _ in range(rng.randint(1, 3))
        ]
        paras.append("\n".join(lines) + " " * rng.randint(0, 2))
    joiners = ["\n\n", "\n\n\n", "\n\n\n\n", "\r\n\r\n"]
    return "".join(p + rng.choice(joiners) for p in paras)


def test_paragraphs_cover_text_exactly_property() -> None:  # AC-P3.4
    rng = random.Random(20261205)  # noqa: S311 - test data, not secrets
    for _ in range(300):
        text = normalise(_random_text(rng))
        paras = split_paragraphs(text)
        assert paras, text
        assert [p.n for p in paras] == list(range(1, len(paras) + 1))  # p1, p2 … no gaps
        assert paras[0].char_start == 0 and paras[-1].char_end == len(text)
        for a, b in itertools.pairwise(paras):
            assert a.char_end == b.char_start  # no gap, no overlap
        for p in paras:
            assert text[p.char_start : p.char_end].rstrip() == p.text and p.text.strip()
            assert "\n\n" not in p.text
            assert len(p.text) <= MAX_PARAGRAPH
            if p.text.startswith("#"):
                assert "\n" not in p.text  # a heading is its own paragraph


def test_snapshot_id_is_hash_of_stored_text_property() -> None:  # AC-P3.2 (unit half)
    rng = random.Random(7)  # noqa: S311 - test data, not secrets
    for _ in range(300):
        text = normalise(_random_text(rng))
        assert normalise(text) == text  # stable: hashing the stored text again gives the id
        assert sha256_text(text) == sha256_text(normalise(text))


def test_empty_text_has_no_paragraphs() -> None:
    assert split_paragraphs("") == []


@pytest.mark.asyncio
async def test_recording_round_trips_through_json(tmp_path: Path) -> None:
    page = PageText("Body " * 60, "T", "A", date(2026, 1, 2), "meta", "trafilatura")
    rec = Recording()
    rec.add_page("https://a.example/", PageOutcome("https://a.example/", "ok", None, "",
                                                    "https://a.example/", 200, page))  # fmt: skip
    rec.add_page("https://b.example/", PageOutcome("https://b.example/", "unavailable",
                                                    "paywall", "x"))  # fmt: skip
    rec.add_search("ab" * 32, [{"url": "https://a.example/", "rank": 1}])
    path = tmp_path / "rec.json"
    rec.save(path)
    loaded = Recording.load(path)
    replay = ReplayPages(loaded)
    got = await replay.fetch("https://a.example/#frag")
    assert got.page == page and got.status == "ok"
    assert (await replay.fetch("https://b.example/")).reason == "paywall"
    assert (await replay.fetch("https://c.example/")).reason == "not_recorded"
    assert loaded.search("ab" * 32) == [{"url": "https://a.example/", "rank": 1}]


def test_long_block_splits_at_sentence_end_and_heading_stands_alone() -> None:  # D11
    sentence = "Invoices should be numbered without gaps so auditors are happy. "
    block = sentence * 40  # ~2,600 characters, one block
    text = normalise(f"# Title\nIntro line under the title.\n\n{block}")
    paras = split_paragraphs(text)
    assert paras[0].text == "# Title"
    assert paras[1].text == "Intro line under the title."
    long_parts = paras[2:]
    assert len(long_parts) >= 3
    assert all(p.text.endswith("happy.") for p in long_parts)  # cut after a full sentence
    assert all(len(p.text) <= MAX_PARAGRAPH for p in long_parts)
    assert "".join(text[p.char_start : p.char_end] for p in paras) == text


def test_block_without_sentence_end_or_spaces_still_splits() -> None:
    text = "x" * 3000
    paras = split_paragraphs(text)
    assert [len(p.text) for p in paras] == [1200, 1200, 600]
    assert "".join(text[p.char_start : p.char_end] for p in paras) == text
