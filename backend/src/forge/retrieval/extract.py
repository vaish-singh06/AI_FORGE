"""Turn a fetched body into plain text (M2 P1). HTML goes through trafilatura; PDFs through the
sandboxed PDF extractor; plain text is decoded strictly."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

import trafilatura

from forge.intake.pdf import PdfError, extract_pdf_text
from forge.intake.text import TextInputError, decode_text
from forge.retrieval.fetch import FetchError, FetchResult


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
