"""Record and replay of LLM responses, keyed by a hash of the full request.

Fixtures hold the request hash, model, prompt version and the response only. They never
contain the API key, headers or account data, and are safe to commit.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from forge.gateway.errors import ReplayMissingError
from forge.gateway.pricing import TokenUsage


def request_hash(request: dict[str, Any]) -> str:
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class RecordedResponse:
    text: str
    stop_reason: str | None
    model: str
    usage: TokenUsage


def _path(directory: Path, digest: str) -> Path:
    if len(digest) != 64 or not all(c in "0123456789abcdef" for c in digest):
        raise ValueError("invalid request hash")
    return directory / f"{digest}.json"


def save(directory: Path, digest: str, prompt_version: str, response: RecordedResponse) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    path = _path(directory, digest)
    payload = {
        "request_hash": digest,
        "prompt_version": prompt_version,
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "response": {
            "text": response.text,
            "stop_reason": response.stop_reason,
            "model": response.model,
            "usage": asdict(response.usage),
        },
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def load(directory: Path, digest: str) -> RecordedResponse:
    path = _path(directory, digest)
    if not path.is_file():
        raise ReplayMissingError(
            f"no recorded response {digest[:12]}… in {directory}; run once in LLM_MODE=record"
        )
    data = json.loads(path.read_text(encoding="utf-8"))["response"]
    return RecordedResponse(
        text=data["text"],
        stop_reason=data["stop_reason"],
        model=data["model"],
        usage=TokenUsage(**data["usage"]),
    )
