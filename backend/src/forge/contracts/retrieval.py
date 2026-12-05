"""Retrieval contracts (M3, ADR-014): search results, snapshots and their paragraphs.

These are data contracts, not pipeline artifacts: M4's research agents read them through the
retrieval library. Every field is capped; text from the web is untrusted and stays plain text.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

#: Shape and length only: the safe fetcher decides whether a URL may be fetched.
Url = Annotated[str, Field(min_length=8, max_length=2048, pattern=r"^https?://")]
Sha256 = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Tier = Literal["T1", "T2", "T3", "T4"]
DateSource = Literal["json_ld", "meta", "time_tag", "htmldate", "unknown"]
MAX_TEXT = 2_000_000


class _Data(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)

    schema_version: Literal["1.0"] = "1.0"


class SearchResult(_Data):
    url: Url
    title: Annotated[str, Field(max_length=500)] = ""
    snippet: Annotated[str, Field(max_length=2000)] = ""
    provider: Annotated[str, Field(min_length=1, max_length=30)]
    rank: Annotated[int, Field(ge=1, le=100)]
    published_at: date | None = None


class _Exact(_Data):
    """Text is kept byte for byte: stripping it would change its hash (AC-M3.4)."""

    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=False)


class Paragraph(_Exact):
    snapshot_id: Sha256
    n: Annotated[int, Field(ge=1)]
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    char_start: Annotated[int, Field(ge=0)]
    char_end: Annotated[int, Field(ge=1)]


class Snapshot(_Exact):
    """A fetched page as M4 sees it. ``id`` is the SHA-256 of ``text`` (AC-M3.4)."""

    id: Sha256
    url: Url
    final_url: Url | None = None
    fetched_at: datetime
    title: Annotated[str, Field(max_length=500)] = ""
    author: Annotated[str, Field(max_length=300)] | None = None
    published_at: date | None = None
    date_source: DateSource = "unknown"
    text: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    word_count: Annotated[int, Field(ge=0)]
    tier: Tier
    tier_rule: Annotated[str, Field(max_length=200)] = ""
    extractor: Annotated[str, Field(min_length=1, max_length=30)]
    http_status: Annotated[int, Field(ge=100, le=599)] | None = None


#: Exported to ``docs/schemas/`` next to the artifact contracts.
DATA_CONTRACTS: tuple[type[_Data], ...] = (SearchResult, Snapshot, Paragraph)
