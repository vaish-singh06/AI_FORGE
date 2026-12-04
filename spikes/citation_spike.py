# /// script
# requires-python = ">=3.12"
# dependencies = ["anthropic>=0.75", "httpx>=0.28"]
# ///
"""Citation spike (roadmap AC-M0.4 / TC-M0.4).

Fetches a public documentation page, stores its text, sends it to Claude as a document
with citations enabled, prints each cited_text and checks it appears word for word in
the stored text. Proves the "own retrieval + citations" approach before M3/M4.

    uv run spikes/citation_spike.py [URL]

Cost: one short request (well under US$0.10). The key is read from the environment or
.env and never printed. Output is saved to spikes/output/ (git-ignored).
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "spikes" / "output"
MODEL = "claude-opus-5-5"
DEFAULT_URL = "https://www.rfc-editor.org/rfc/rfc9457.txt"  # plain-text public spec
QUESTION = "What media type does a problem details JSON object use, and which members can it have?"
MAX_PAGE_CHARS = 200_000


def api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("ANTHROPIC_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key:
        sys.exit("ANTHROPIC_API_KEY is not set. Nothing was sent.")
    return key


def main(argv: list[str]) -> int:
    url = argv[1] if len(argv) > 1 else DEFAULT_URL
    if not url.startswith("https://"):
        sys.exit("Only https:// URLs are allowed.")
    response = httpx.get(url, timeout=20, follow_redirects=False)
    response.raise_for_status()
    page = response.text[:MAX_PAGE_CHARS]
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "page.txt").write_text(page, encoding="utf-8")

    import anthropic

    client = anthropic.Anthropic(api_key=api_key())
    message = client.messages.create(
        model=MODEL,
        max_tokens=1024,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "document",
                        "source": {"type": "text", "media_type": "text/plain", "data": page},
                        "title": url,
                        "citations": {"enabled": True},
                    },
                    {"type": "text", "text": QUESTION},
                ],
            }
        ],
    )

    results = []
    for block in message.content:
        for citation in getattr(block, "citations", None) or []:
            cited = citation.cited_text
            found = cited.strip() in page
            results.append({"cited_text": cited, "found_word_for_word": found})
            print(f"[{'FOUND' if found else 'NOT FOUND'}] {cited.strip()[:160]!r}")
    (OUT / "result.json").write_text(
        json.dumps(
            {
                "url": url,
                "model": message.model,
                "input_tokens": message.usage.input_tokens,
                "output_tokens": message.usage.output_tokens,
                "citations": results,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    if not results:
        print("No citations returned.")
        return 1
    found = sum(r["found_word_for_word"] for r in results)
    print(f"{found}/{len(results)} citations found word for word in the stored page")
    return 0 if found >= 1 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
