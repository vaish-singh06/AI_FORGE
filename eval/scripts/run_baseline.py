# /// script
# requires-python = ">=3.12"
# dependencies = ["anthropic>=0.75", "pyyaml>=6.0.2"]
# ///
"""Single-prompt baseline for the FORGE evaluation (M0 P8, ADR-006).

Sends each chosen *dev* idea to Claude with one plain prompt and saves the answer, so
FORGE can later be compared against "just ask the model". LOCAL ONLY: it refuses to run
in CI, and the API key is read from the environment or the repo-root .env, never printed.

    uv run eval/scripts/run_baseline.py --dry-run          # show the cost estimate only
    uv run eval/scripts/run_baseline.py                     # run idea-01, idea-03, idea-05
    uv run eval/scripts/run_baseline.py --ideas idea-02 --max-usd 1

Prices are flags because they change: check https://www.anthropic.com/pricing before a
real run and pass --input-usd-per-mtok / --output-usd-per-mtok if they differ.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
IDEAS_FILE = ROOT / "eval" / "ideas.yaml"
OUT_DIR = ROOT / "eval" / "baseline"

MODEL = "claude-opus-5-5"
DEFAULT_IDEAS = ["idea-01", "idea-03", "idea-05"]  # one dev idea per difficulty: S, M, L
PROMPT = "Write a PRD with market research and an architecture for this idea:\n\n{idea}"
MAX_TOKENS = 16_000
# Conservative: real tokenisers give ~4 characters per token for English; assume 3.
CHARS_PER_TOKEN_ESTIMATE = 3


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    p.add_argument("--ideas", nargs="+", default=DEFAULT_IDEAS, help="dev idea IDs to run")
    p.add_argument(
        "--max-usd", type=float, default=2.0, help="abort if the worst-case estimate is higher"
    )
    p.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    p.add_argument("--input-usd-per-mtok", type=float, default=5.0)
    p.add_argument("--output-usd-per-mtok", type=float, default=25.0)
    p.add_argument("--dry-run", action="store_true", help="print the estimate and stop")
    p.add_argument("--force", action="store_true", help="overwrite existing outputs")
    return p.parse_args(argv)


def load_dev_ideas(ids: list[str]) -> list[dict[str, Any]]:
    ideas = {i["id"]: i for i in yaml.safe_load(IDEAS_FILE.read_text(encoding="utf-8"))}
    chosen = []
    for idea_id in ids:
        idea = ideas.get(idea_id)
        if idea is None:
            sys.exit(f"unknown idea {idea_id}")
        if idea["split"] != "dev":
            sys.exit(f"{idea_id} is held-out: held-out ideas are baselined only in M13 (ADR-006)")
        chosen.append(idea)
    return chosen


def cost_usd(input_tokens: int, output_tokens: int, args: argparse.Namespace) -> float:
    return (input_tokens * args.input_usd_per_mtok + output_tokens * args.output_usd_per_mtok) / 1e6


def worst_case_usd(ideas: list[dict[str, Any]], args: argparse.Namespace) -> float:
    total = 0.0
    for idea in ideas:
        prompt = PROMPT.format(idea=idea["idea_text"].strip())
        input_tokens = math.ceil(len(prompt) / CHARS_PER_TOKEN_ESTIMATE) + 50
        total += cost_usd(input_tokens, args.max_tokens, args)
    return total


def read_api_key() -> str:
    key = os.environ.get("ANTHROPIC_API_KEY", "")
    env_file = ROOT / ".env"
    if not key and env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("ANTHROPIC_API_KEY="):
                key = line.split("=", 1)[1].strip().strip('"').strip("'")
    if not key or key == "changeme":
        sys.exit("ANTHROPIC_API_KEY is not set (environment or .env). Nothing was sent.")
    return key


def git_sha() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    try:
        return subprocess.run(  # noqa: S603 - fixed arguments, resolved git path
            [git, "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def run_one(client: Any, idea: dict[str, Any], args: argparse.Namespace) -> float:
    out = OUT_DIR / idea["id"]
    if out.exists() and not args.force:
        print(f"{idea['id']}: output exists, skipping (use --force to overwrite)")
        return 0.0
    prompt = PROMPT.format(idea=idea["idea_text"].strip())
    started = datetime.now(UTC)
    with client.messages.stream(
        model=MODEL,
        max_tokens=args.max_tokens,
        thinking={"type": "adaptive"},
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        message = stream.get_final_message()
    text = "".join(block.text for block in message.content if block.type == "text")
    usage = message.usage
    cost = cost_usd(usage.input_tokens, usage.output_tokens, args)

    out.mkdir(parents=True, exist_ok=True)
    (out / "output.md").write_text(text, encoding="utf-8")
    meta = {
        "idea_id": idea["id"],
        "model": message.model,
        "prompt": prompt,
        "max_tokens": args.max_tokens,
        "thinking": "adaptive",
        "started_at": started.isoformat(),
        "finished_at": datetime.now(UTC).isoformat(),
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "cost_usd": round(cost, 4),
        "prices_usd_per_mtok": {
            "input": args.input_usd_per_mtok,
            "output": args.output_usd_per_mtok,
        },
        "stop_reason": message.stop_reason,
        "script_git_sha": git_sha(),
    }
    (out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"{idea['id']}: {usage.input_tokens} in / {usage.output_tokens} out, "
        f"US${cost:.4f}, stop_reason={message.stop_reason}"
    )
    return cost


def main(argv: list[str]) -> int:
    if os.environ.get("CI"):
        sys.exit("run_baseline.py runs locally only, never in CI.")
    args = parse_args(argv)
    ideas = load_dev_ideas(args.ideas)
    estimate = worst_case_usd(ideas, args)
    print(
        f"{len(ideas)} idea(s), model {MODEL}, worst-case estimate US${estimate:.2f} "
        f"(cap US${args.max_usd:.2f})"
    )
    if estimate > args.max_usd:
        print("ABORTED: estimate is above --max-usd. No API call was made.")
        return 2
    if args.dry_run:
        print("Dry run: no API call was made.")
        return 0

    import anthropic  # imported late so the checks above need no key and no network

    client = anthropic.Anthropic(api_key=read_api_key())
    total = sum(run_one(client, idea, args) for idea in ideas)
    print(f"Total actual cost: US${total:.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
