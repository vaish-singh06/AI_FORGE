"""PDF text extraction in a separate, resource-limited process (M2 P1, ADR-013 §5).

PDF parsers are a classic attack surface (deeply nested objects, decompression bombs,
infinite loops). The parent checks the magic bytes, then a child process runs pypdf with a
CPU limit, an address-space limit and a wall-clock timeout. Whatever happens in the child,
the API gets either text or a short, user-facing reason.

Run as ``python -I -m forge.intake.pdf`` with the PDF on stdin; prints one JSON object.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import sys
from dataclasses import dataclass

MAX_PAGES = 50
MAX_TEXT_CHARS = 400_000
MIN_TEXT_CHARS = 20  # less than this over the whole file means "no text layer"
TIMEOUT_S = 20.0
MEMORY_LIMIT_BYTES = 768 * 1024 * 1024
CPU_LIMIT_S = 20

MESSAGES = {
    "not_pdf": "That file is not a PDF.",
    "encrypted": "That PDF is password-protected. Remove the password and upload it again.",
    "too_many_pages": f"That PDF has more than {MAX_PAGES} pages.",
    "no_text": (
        "This PDF has no text layer (it looks scanned). Paste the text or upload a text PDF."
    ),
    "malformed": "That PDF could not be read. It may be damaged.",
    "timeout": "That PDF took too long to read. It may be damaged or too complex.",
}


class PdfError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(MESSAGES[code])
        self.code = code


@dataclass(frozen=True)
class PdfText:
    text: str
    pages: int


def looks_like_pdf(data: bytes) -> bool:
    # The header may follow a little junk; real readers accept it within the first KB.
    return b"%PDF-" in data[:1024]


async def extract_pdf_text(data: bytes, *, timeout_s: float = TIMEOUT_S) -> PdfText:
    """Extract text in a child process. Raises PdfError with a user-facing message."""
    from forge.intake.text import normalise

    if not looks_like_pdf(data):
        raise PdfError("not_pdf")
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-I",
        "-m",
        "forge.intake.pdf",
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.DEVNULL,
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(data), timeout=timeout_s)
    except TimeoutError as exc:
        proc.kill()
        await proc.wait()
        raise PdfError("timeout") from exc
    try:
        result = json.loads(out.decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:  # crashed, killed by a limit, or garbage
        raise PdfError("malformed") from exc
    if not result.get("ok"):
        code = result.get("code")
        raise PdfError(code if code in MESSAGES else "malformed")
    text = normalise(str(result["text"]))
    if len(text) < MIN_TEXT_CHARS:
        raise PdfError("no_text")
    return PdfText(text=text, pages=int(result["pages"]))


# ---- child process -------------------------------------------------------------------------
def _limit_resources() -> None:
    import resource

    for limit, value in (
        (resource.RLIMIT_CPU, CPU_LIMIT_S),
        (resource.RLIMIT_AS, MEMORY_LIMIT_BYTES),
        (resource.RLIMIT_FSIZE, 0),  # the child never needs to write files
        (resource.RLIMIT_NOFILE, 32),
    ):
        # macOS refuses or ignores some limits (RLIMIT_AS); Linux containers enforce them all.
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(limit, (value, value))


def _child(data: bytes) -> dict[str, object]:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            return {"ok": False, "code": "encrypted"}
        pages = len(reader.pages)
        if pages > MAX_PAGES:
            return {"ok": False, "code": "too_many_pages"}
        parts: list[str] = []
        size = 0
        for page in reader.pages:
            chunk = page.extract_text() or ""
            parts.append(chunk)
            size += len(chunk)
            if size >= MAX_TEXT_CHARS:
                break
        return {"ok": True, "pages": pages, "text": "\n\n".join(parts)[:MAX_TEXT_CHARS]}
    except (PdfReadError, ValueError, KeyError, TypeError, RecursionError, MemoryError):
        return {"ok": False, "code": "malformed"}
    except Exception:
        return {"ok": False, "code": "malformed"}


def main() -> None:  # pragma: no cover - exercised through extract_pdf_text in a subprocess
    _limit_resources()
    data = sys.stdin.buffer.read()
    sys.stdout.write(json.dumps(_child(data)))
    sys.stdout.flush()


if __name__ == "__main__":  # pragma: no cover
    main()
