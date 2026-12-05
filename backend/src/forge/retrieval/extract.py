"""Turn a fetched body into plain text. M2 P1: idea links (``extract_text``). M3 P2: research
pages with metadata and a reason when there is no usable text (``extract_research_page``).
HTML goes through trafilatura; PDFs through the sandboxed PDF extractor; plain text is decoded
strictly."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import date

import trafilatura

from forge.intake.pdf import PdfError, extract_pdf_text
from forge.intake.text import TextInputError, decode_text
from forge.retrieval.dates import publish_date
from forge.retrieval.fetch import FetchError, FetchResult
from forge.retrieval.text import normalise


@dataclass(frozen=True)
class Extracted:
    title: str
    text: str


def _html_to_text(body: bytes) -> Extracted:
    html = body.decode("utf-8", errors="replace")
    text = trafilatura.extract(
        html, include_comments=False, include_tables=True, include_links=False, fast=True
    )
    meta = trafilatura.extract_metadata(html)
    title = (meta.title if meta and meta.title else "") or ""
    return Extracted(title=title[:200], text=text or "")


async def extract_text(result: FetchResult) -> Extracted:
    """Raises FetchError (user-facing) when no usable text comes out."""
    if result.media_type == "application/pdf":
        try:
            pdf = await extract_pdf_text(result.body)
        except PdfError as exc:
            raise FetchError(str(exc)) from exc
        return Extracted(title="", text=pdf.text)
    if result.media_type == "text/plain":
        try:
            return Extracted(title="", text=decode_text(result.body))
        except TextInputError as exc:
            raise FetchError(str(exc)) from exc
    extracted = await asyncio.to_thread(_html_to_text, result.body)
    if not extracted.text.strip():
        raise FetchError("No readable text was found on that page.")
    return extracted


# ---- M3: research pages (ADR-014 D6, D13) ---------------------------------------------------
MIN_TEXT_CHARS = 200
_JS_HINTS = (
    "enable javascript",
    "javascript is required",
    "javascript is disabled",
    "requires javascript",
    "you need to enable javascript",
)
_PAYWALL_HINTS = ("subscribe to continue", "subscribe to read", "already a subscriber", "paywall")


@dataclass(frozen=True)
class PageText:
    """Clean text and metadata of a research page, or why there is none."""

    text: str  # normalised; "" when unavailable
    title: str
    author: str | None
    published_at: date | None
    date_source: str
    extractor: str
    reason: str | None = None  # js_required | paywall | too_short | no_text (when text == "")


def _classify_empty(page: str) -> str:
    low = page.lower()
    if '"isaccessibleforfree": false' in low.replace("'", '"') or any(
        h in low for h in _PAYWALL_HINTS
    ):
        return "paywall"
    scripts = low.count("<script")
    if any(h in low for h in _JS_HINTS) or (
        scripts >= 3 and any(f'id="{root}"' in low for root in ("root", "app", "__next", "__nuxt"))
    ):
        return "js_required"
    return "too_short"


def _research_html(body: bytes) -> PageText:
    page = body.decode("utf-8", errors="replace")
    text = trafilatura.extract(
        page,
        output_format="markdown",  # keeps headings and lists (roadmap)
        include_comments=False,
        include_tables=True,
        include_links=False,
        include_images=False,
        include_formatting=True,
        fast=True,
    )
    meta = trafilatura.extract_metadata(page)
    title = ((meta.title if meta and meta.title else "") or "")[:500]
    author = (meta.author[:300] if meta and meta.author else None) or None
    published, source = publish_date(page)
    clean = normalise(text or "")
    if len(clean) < MIN_TEXT_CHARS:
        return PageText("", title, author, published, source, "trafilatura", _classify_empty(page))
    return PageText(clean, title, author, published, source, "trafilatura")


async def extract_research_page(result: FetchResult) -> PageText:
    """Text and metadata for M3 snapshots. Never raises for an empty page: it reports why."""
    if result.media_type == "application/pdf":
        try:
            pdf = await extract_pdf_text(result.body)
        except PdfError:
            return PageText("", "", None, None, "unknown", "pypdf", "no_text")
        clean = normalise(pdf.text)
        reason = None if len(clean) >= MIN_TEXT_CHARS else "too_short"
        return PageText(clean if not reason else "", "", None, None, "unknown", "pypdf", reason)
    if result.media_type == "text/plain":
        try:
            clean = normalise(decode_text(result.body))
        except TextInputError:
            return PageText("", "", None, None, "unknown", "plain", "no_text")
        reason = None if len(clean) >= MIN_TEXT_CHARS else "too_short"
        return PageText(clean if not reason else "", "", None, None, "unknown", "plain", reason)
    return await asyncio.to_thread(_research_html, result.body)
