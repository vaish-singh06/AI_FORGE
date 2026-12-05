"""Publish dates from page markup only (ADR-014 D13, AC-M3.5): never guessed.

Order: JSON-LD ``datePublished`` → ``<meta>`` publish tags → a ``<time datetime>`` in the article
→ htmldate on the markup (no extensive search, no URL). A date must parse, must not be in the
future and must not be before 1995; otherwise the date is ``unknown``. The fetch date and the URL
are never used.
"""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from typing import Any

from lxml import html as lxml_html  # type: ignore[import-untyped]

EARLIEST = date(1995, 1, 1)
_META_KEYS = (
    "article:published_time",
    "og:article:published_time",
    "datepublished",
    "pubdate",
    "publishdate",
    "publish-date",
    "date",
    "dc.date.issued",
    "dcterms.created",
    "dc.date",
    "citation_publication_date",
    "sailthru.date",
)
_ARTICLE_TYPES = {
    "article", "newsarticle", "blogposting", "report", "techarticle", "scholarlyarticle",
    "webpage", "reportagenewsarticle", "analysisnewsarticle",
}  # fmt: skip


def _valid(value: Any, today: date) -> date | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    parsed: date | None = None
    try:
        dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        parsed = dt.astimezone(UTC).date() if dt.tzinfo else dt.date()
    except ValueError:
        try:
            parsed = date.fromisoformat(raw[:10])
        except ValueError:
            return None
    return parsed if EARLIEST <= parsed <= today else None


def _ld_nodes(data: Any) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [n for item in data for n in _ld_nodes(item)]
    if not isinstance(data, dict):
        return []
    nodes = [data]
    graph = data.get("@graph")
    if isinstance(graph, list):
        nodes += [n for item in graph for n in _ld_nodes(item)]
    return nodes


def _types(node: dict[str, Any]) -> set[str]:
    t = node.get("@type")
    values = t if isinstance(t, list) else [t]
    return {v.lower() for v in values if isinstance(v, str)}


def from_json_ld(doc: Any, today: date) -> date | None:
    for script in doc.xpath('//script[@type="application/ld+json"]'):
        try:
            data = json.loads(script.text_content() or "")
        except (ValueError, TypeError):
            continue
        for node in _ld_nodes(data):
            if _types(node) & _ARTICLE_TYPES and (d := _valid(node.get("datePublished"), today)):
                return d
    return None


def from_meta(doc: Any, today: date) -> date | None:
    for meta in doc.xpath("//meta[@content]"):
        key = (meta.get("property") or meta.get("name") or meta.get("itemprop") or "").lower()
        if key in _META_KEYS and (d := _valid(meta.get("content"), today)):
            return d
    return None


def from_time_tag(doc: Any, today: date) -> date | None:
    for xpath in (
        '//*[@itemprop="datePublished"][@datetime or @content]',
        "//article//time[@datetime]",
    ):
        for el in doc.xpath(xpath):
            if d := _valid(el.get("datetime") or el.get("content"), today):
                return d
    return None


def from_htmldate(page: str, today: date) -> date | None:
    from htmldate import find_date

    try:
        found = find_date(
            page,
            extensive_search=False,  # markup only: no guessing from free text or the URL
            original_date=True,
            outputformat="%Y-%m-%d",
            max_date=today.isoformat(),
            min_date=EARLIEST.isoformat(),
        )
    except Exception:  # htmldate raises assorted errors on odd markup
        return None
    return _valid(found, today)


def publish_date(page: str, today: date | None = None) -> tuple[date | None, str]:
    """Returns (date, source); source is one of json_ld, meta, time_tag, htmldate, unknown."""
    today = today or datetime.now(UTC).date()
    try:
        doc = lxml_html.fromstring(page)
    except (ValueError, lxml_html.etree.ParserError):
        return None, "unknown"
    for source, finder in (
        ("json_ld", from_json_ld),
        ("meta", from_meta),
        ("time_tag", from_time_tag),
    ):
        if d := finder(doc, today):
            return d, source
    if d := from_htmldate(page, today):
        return d, "htmldate"
    return None, "unknown"
