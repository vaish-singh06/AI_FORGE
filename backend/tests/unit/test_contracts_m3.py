"""M3 P0 (AC-P0.1): retrieval contracts keep the roadmap fields and caps."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from forge.contracts.retrieval import Paragraph, SearchResult, Snapshot

TEXT = "  Pricing\n\nThe free plan has 3 users.  "
SHA = hashlib.sha256(TEXT.encode()).hexdigest()


def _snapshot(**over: object) -> Snapshot:
    data: dict[str, object] = {
        "id": SHA,
        "url": "https://example.com/pricing",
        "fetched_at": datetime(2026, 12, 5, tzinfo=UTC),
        "text": TEXT,
        "word_count": 7,
        "tier": "T1",
        "extractor": "trafilatura",
    }
    return Snapshot.model_validate(data | over)


def test_search_result_fields_and_caps() -> None:
    r = SearchResult(url="https://a.example/x", title="A", snippet="s", provider="mock", rank=1)
    assert r.published_at is None and r.schema_version == "1.0"
    for bad in (
        {"url": "ftp://a.example/"},
        {"url": "https://" + "a" * 2050},
        {"title": "t" * 501},
        {"snippet": "s" * 2001},
        {"rank": 0},
        {"provider": ""},
        {"extra": 1},
    ):
        with pytest.raises(ValidationError):
            SearchResult.model_validate(
                {"url": "https://a.example/", "provider": "mock", "rank": 1} | bad
            )


def test_snapshot_keeps_text_exactly_so_the_hash_holds() -> None:
    s = _snapshot()
    assert s.text == TEXT  # leading/trailing spaces kept
    assert hashlib.sha256(s.text.encode()).hexdigest() == s.id
    assert s.date_source == "unknown" and s.published_at is None


@pytest.mark.parametrize(
    "bad",
    [
        {"id": "A" * 64},
        {"id": "abc"},
        {"tier": "primary"},
        {"tier": "T5"},
        {"date_source": "guess"},
        {"text": ""},
        {"text": "x" * 2_000_001},
        {"title": "t" * 501},
        {"author": "a" * 301},
        {"http_status": 99},
        {"word_count": -1},
        {"url": "file:///etc/passwd"},
    ],
)
def test_snapshot_rejects(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _snapshot(**bad)


def test_paragraph_numbering_starts_at_one() -> None:
    Paragraph(snapshot_id=SHA, n=1, text="Pricing", char_start=2, char_end=9)
    with pytest.raises(ValidationError):
        Paragraph(snapshot_id=SHA, n=0, text="x", char_start=0, char_end=1)
