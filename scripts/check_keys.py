# /// script
# requires-python = ">=3.12"
# dependencies = ["anthropic>=0.75"]
# ///
"""Check that the external API keys in .env are present and work (roadmap AC-M0.3).

    uv run scripts/check_keys.py

Prints one line per key and never prints a key. The Anthropic check reads the model's
metadata (no tokens are generated, so it costs nothing). Search and extraction keys are
optional until their providers are chosen in M3.
Exit code: 0 if every required key works, 1 otherwise.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "claude-opus-5-5"
REQUIRED = ["ANTHROPIC_API_KEY"]
OPTIONAL_UNTIL_M3 = ["SEARCH_API_KEY", "EXTRACTION_API_KEY"]


def load_env() -> dict[str, str]:
    values: dict[str, str] = {}
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                name, value = line.split("=", 1)
                values[name.strip()] = value.strip().strip('"').strip("'")
    for name in REQUIRED + OPTIONAL_UNTIL_M3:
        if os.environ.get(name):
            values[name] = os.environ[name]
    return values


def check_anthropic(key: str) -> tuple[bool, str]:
    import anthropic

    try:
        model = anthropic.Anthropic(api_key=key).models.retrieve(MODEL)
    except anthropic.AuthenticationError:
        return False, "rejected (401): the key is wrong or revoked"
    except anthropic.PermissionDeniedError:
        return False, f"no access to {MODEL} (403)"
    except anthropic.APIConnectionError:
        return False, "could not reach api.anthropic.com"
    except anthropic.APIStatusError as e:
        return False, f"API error {e.status_code}"
    return True, f"works ({model.id})"


def main() -> int:
    env = load_env()
    ok = True
    for name in REQUIRED:
        if not env.get(name) or env[name] == "changeme":
            print(f"FAIL  {name}: missing in .env")
            ok = False
            continue
        good, detail = check_anthropic(env[name])
        print(f"{'OK  ' if good else 'FAIL'}  {name}: {detail}")
        ok &= good
    for name in OPTIONAL_UNTIL_M3:
        state = (
            "set (checked from M3)" if env.get(name) else "not configured (provider chosen in M3)"
        )
        print(f"SKIP  {name}: {state}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
