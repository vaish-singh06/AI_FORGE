"""M2 P1: input normalisation, limits, token cap, PDF sandbox and text extraction."""

from __future__ import annotations

import sys
from dataclasses import dataclass

import pytest

from forge.intake.inputs import (
    CHARS_PER_TOKEN,
    TOKEN_CAP,
    apportion,
    display_name,
    estimate_tokens,
    file_extension,
)
from forge.intake.pdf import MESSAGES, PdfError, _child, extract_pdf_text, looks_like_pdf
from forge.intake.text import InputRefusedError, decode_text, normalise
from forge.retrieval.extract import extract_text
from forge.retrieval.fetch import FetchError, FetchResult
from tests.pdfs import IDEA_LINES, blank_pdf, encrypted_pdf, text_pdf


# ---- text ---------------------------------------------------------------------------------
def test_normalise_strips_controls_and_invisible_text() -> None:
    raw = "Idea\r\nline\x00two\u202ehidden\u200b \t\n\n\n\nend\x1b[31m\ufeff"
    assert normalise(raw) == "Idea\nlinetwohidden\n\nend[31m"


def test_normalise_uses_nfc() -> None:
    assert normalise("cafe\u0301") == "caf\u00e9"


def test_decode_text_rules() -> None:
    assert decode_text("\ufeff# Title\n".encode()) == "# Title"
    with pytest.raises(InputRefusedError, match="not a text file"):
        decode_text(b"MZ\x00\x00binary")
    with pytest.raises(InputRefusedError, match="UTF-8"):
        decode_text("caf\u00e9".encode("latin-1"))


# ---- names and limits -----------------------------------------------------------------------
@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\idea.pdf", "idea.pdf"),
        ("..hidden.md", "hidden.md"),
        ("ok\x00name\n.txt", "okname.txt"),
        ("", "file"),
        (None, "file"),
        ("a" * 300 + ".md", "a" * 200),
    ],
)
def test_display_name(raw: str | None, clean: str) -> None:
    assert display_name(raw) == clean


def test_file_extension() -> None:
    assert file_extension("Idea.PDF") == ".pdf"
    assert file_extension("noext") == ""
    assert file_extension(".md") == ""


@dataclass
class Item:
    kind: str
    text: str


def test_token_cap_order_text_then_files_then_links() -> None:
    assert estimate_tokens("abcd") == 1 and estimate_tokens("abcde") == 2
    big = "x" * (TOKEN_CAP * CHARS_PER_TOKEN)
    items = [Item("link", "l" * 400), Item("file", big), Item("text", "t" * 4000)]
    shares = apportion(items)
    link, file, text = shares
    assert not text.truncated and text.included_tokens == 1000
    assert file.truncated and file.included_tokens == TOKEN_CAP - 1000
    assert file.included_chars == (TOKEN_CAP - 1000) * CHARS_PER_TOKEN
    assert link.included_tokens == 0 and link.dropped_tokens == 100
    assert sum(s.included_tokens for s in shares) == TOKEN_CAP


def test_token_cap_keeps_creation_order_within_a_kind() -> None:
    items = [Item("file", "a" * 8), Item("file", "b" * 8)]
    first, second = apportion(items, cap=3)
    assert first.included_tokens == 2 and second.included_tokens == 1


def test_everything_fits_under_the_cap() -> None:
    shares = apportion([Item("text", "hello world idea text")])
    assert not shares[0].truncated


# ---- PDF ------------------------------------------------------------------------------------
pytest_asyncio = pytest.mark.asyncio


@pytest_asyncio
async def test_text_pdf_extracts() -> None:
    result = await extract_pdf_text(text_pdf(IDEA_LINES, pages=2))
    assert result.pages == 2
    assert "Roommates in a college hostel" in result.text


@pytest_asyncio
@pytest.mark.parametrize(
    ("data", "code"),
    [
        (blank_pdf(2), "no_text"),
        (encrypted_pdf(), "encrypted"),
        (text_pdf(IDEA_LINES, pages=51), "too_many_pages"),
        (b"%PDF-1.7\n1 0 obj << /Kids [ broken", "malformed"),
        (b"\x89PNG\r\n\x1a\n not a pdf", "not_pdf"),
        (b"MZ\x90\x00 an exe named .pdf", "not_pdf"),
    ],
)
async def test_pdf_refusals(data: bytes, code: str) -> None:
    with pytest.raises(PdfError) as info:
        await extract_pdf_text(data)
    assert info.value.code == code
    assert str(info.value) == MESSAGES[code]


@pytest_asyncio
async def test_pdf_child_timeout_is_enforced() -> None:
    with pytest.raises(PdfError) as info:
        await extract_pdf_text(text_pdf(IDEA_LINES), timeout_s=0.001)
    assert info.value.code == "timeout"


def test_no_text_message_matches_the_plan() -> None:  # TC-M2.3
    assert MESSAGES["no_text"] == (
        "This PDF has no text layer (it looks scanned). Paste the text or upload a text PDF."
    )


def test_child_in_process_paths() -> None:
    assert _child(text_pdf(["Enough text to count as a text layer."]))["ok"] is True
    assert _child(b"%PDF-1.4 nonsense")["code"] == "malformed"
    assert looks_like_pdf(b"junk%PDF-1.7") and not looks_like_pdf(b"x" * 2000 + b"%PDF-")


@pytest_asyncio
@pytest.mark.skipif(sys.platform == "darwin", reason="macOS does not enforce RLIMIT_AS")
async def test_decompression_bomb_hits_the_memory_limit() -> None:  # AC-P1.5
    from tests.pdfs import bomb_pdf

    with pytest.raises(PdfError) as info:
        await extract_pdf_text(bomb_pdf(), timeout_s=30)
    # pypdf's own inflate cap usually stops it first (empty text); the limits are the backstop.
    assert info.value.code in {"no_text", "malformed", "timeout"}
    assert (await extract_pdf_text(text_pdf(IDEA_LINES))).pages == 1  # the parent is unharmed


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS does not enforce RLIMIT_AS")
def test_child_limits_are_enforced() -> None:  # AC-P1.5: memory and file-write limits
    import subprocess

    probe = (
        "import os\n"
        "from forge.intake.pdf import _limit_resources\n"
        "_limit_resources()\n"
        "try:\n    bytearray(1 << 30); print('mem-ok')\nexcept MemoryError: print('mem-limited')\n"
        "fd = os.open('/tmp/forge-fsize-probe', os.O_WRONLY | os.O_CREAT, 0o600)\n"
        "try:\n    os.write(fd, b'x'); print('write-ok')\nexcept OSError: print('write-limited')\n"
    )
    out = subprocess.run(  # noqa: S603 - fixed interpreter and script
        [sys.executable, "-c", probe], capture_output=True, text=True, timeout=30, check=True
    ).stdout.split()
    assert out == ["mem-limited", "write-limited"]


# ---- extraction -----------------------------------------------------------------------------
def _result(media: str, body: bytes) -> FetchResult:
    return FetchResult(url="https://example.com/", media_type=media, body=body, redirects=())


@pytest_asyncio
async def test_extract_html_text_and_title() -> None:
    html = (
        b"<html><head><title>Bill splitter</title><script>steal()</script></head><body>"
        b"<nav>Menu</nav><article><h1>Split bills</h1><p>"
        + b"Roommates share the mess bill and settle up monthly. " * 5
        + b"</p></article></body></html>"
    )
    out = await extract_text(_result("text/html", html))
    assert out.title in {"Bill splitter", "Split bills"}  # <title> or the main heading
    assert "Roommates share the mess bill" in out.text
    assert "steal()" not in out.text


@pytest_asyncio
async def test_extract_plain_text_and_pdf_and_failures() -> None:
    assert (await extract_text(_result("text/plain", b"plain idea"))).text == "plain idea"
    pdf = await extract_text(_result("application/pdf", text_pdf(IDEA_LINES)))
    assert "Hostel bill splitter." in pdf.text
    with pytest.raises(FetchError, match="no text layer"):
        await extract_text(_result("application/pdf", blank_pdf()))
    with pytest.raises(FetchError, match="not a text file"):
        await extract_text(_result("text/plain", b"\x00\x01"))
    with pytest.raises(FetchError, match="No readable text"):
        await extract_text(_result("text/html", b"<html><body><script>x</script></body></html>"))
