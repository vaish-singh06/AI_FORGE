"""M2 P5 (AC-P5.1): ask FORGE's clarifying questions for every idea in eval/ideas.yaml.

Runs the intake + interviewer agents with the model you choose and writes, under eval/m2/runs/:

    <date>-<model>.md           one table per idea: questions, decisions, suggestions, defaults
    <date>-<model>.json         the same data plus failures, for score.py
    <date>-<model>-ratings.csv  a blank rating sheet for two raters (see eval/m2/rate.md)

Choose the model with environment variables (the key is read from the environment only and is
never printed or stored; calls are recorded as fixtures so a run can be replayed offline):

    EVAL_PROVIDER=ollama EVAL_MODEL=qwen2.5:7b EVAL_BASE_URL=http://localhost:11434/v1 \\
        uv run --project backend --env-file .env python eval/m2/questions.py

    EVAL_PROVIDER=anthropic EVAL_MODEL=claude-opus-5-5 EVAL_API_KEY=... \\
        uv run --project backend --env-file .env python eval/m2/questions.py

``--stub`` uses FORGE's stub agents instead (no model, no database): it checks the tooling.
Ideas that fail are reported as failures in every output; nothing is silently dropped.
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import re
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from forge.agents.base import AgentContext, InputDoc  # noqa: E402
from forge.agents.intake import IntakeAgent  # noqa: E402
from forge.agents.stubs import stub_clarification  # noqa: E402
from forge.core.config import LLMMode, get_settings  # noqa: E402
from forge.pipeline.states import RunState  # noqa: E402

RUNS_DIR = Path(__file__).resolve().parent / "runs"


SPLITS = ("held-out", "dev", "all")


def load_ideas(
    path: Path = ROOT / "eval" / "ideas.yaml", split: str = "all"
) -> list[dict[str, Any]]:
    """The evaluation ideas. ``held-out`` (10) is the scored set: prompts are never tuned on it;
    tuning rounds use ``dev`` (5)."""
    ideas = yaml.safe_load(path.read_text())
    if not isinstance(ideas, list):
        raise SystemExit(f"{path}: expected a list of ideas")
    if split not in SPLITS:
        raise SystemExit(f"split must be one of {', '.join(SPLITS)}")
    return ideas if split == "all" else [i for i in ideas if i.get("split") == split]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9.]+", "-", text.lower()).strip("-")[:60] or "model"


def _cell(text: str) -> str:
    """Markdown table cell: model text is data, so pipes and newlines are neutralised."""
    return text.replace("|", "\\|").replace("\n", " ").strip()


def _target() -> Any:
    from forge.gateway.client import ModelTarget
    from forge.gateway.providers.catalog import PRESETS, known_price, price_from

    provider, model = os.environ.get("EVAL_PROVIDER", ""), os.environ.get("EVAL_MODEL", "")
    preset = PRESETS.get(provider)
    if preset is None or not model:
        raise SystemExit(f"set EVAL_PROVIDER (one of {', '.join(PRESETS)}) and EVAL_MODEL")
    key = os.environ.get("EVAL_API_KEY") or None
    if preset.needs_key and not key:
        raise SystemExit(f"{preset.name} needs EVAL_API_KEY")
    base_url = os.environ.get("EVAL_BASE_URL") or preset.base_url or ""
    price = known_price(provider, model) or price_from(
        Decimal(os.environ.get("EVAL_PRICE_IN", "0")),
        Decimal(os.environ.get("EVAL_PRICE_OUT", "0")),
    )
    return ModelTarget(provider, model, base_url, key, price)


class _Pinned:
    def __init__(self, gateway: Any, target: Any) -> None:
        self.gateway, self.target = gateway, target

    async def call(self, *args: Any, **kwargs: Any) -> Any:
        return await self.gateway.call(*args, target=self.target, **kwargs)


async def ask_all(ideas: list[dict[str, Any]], *, stub: bool) -> tuple[str, list[dict[str, Any]]]:
    """Return (model label, one result per idea: {idea, size, questions} or {idea, error})."""
    settings = get_settings().model_copy(update={"llm_mode": LLMMode.RECORD})
    engine = gateway = None
    label = "stub"
    if not stub:
        from forge.db.session import create_engine, create_session_factory
        from forge.gateway.client import Gateway

        target = _target()
        label = f"{target.provider}-{target.model}"
        engine = create_engine(settings)
        gateway = _Pinned(Gateway(create_session_factory(engine), settings), target)
    results: list[dict[str, Any]] = []
    try:
        for idea in ideas:
            doc = InputDoc(
                id=idea["id"], kind="text", name="Idea description", text=idea["idea_text"]
            )
            try:
                if stub:
                    out = stub_clarification(idea["title"], (doc,))
                else:
                    ctx = AgentContext(
                        run_id=None,  # type: ignore[arg-type]  # evaluation: no run row, no budget
                        stage=RunState.CLARIFYING,
                        project_title=idea["title"],
                        idea_text=idea["idea_text"],
                        settings=settings,
                        gateway=gateway,
                        inputs=(doc,),
                    )
                    out = await IntakeAgent().run(ctx)
                results.append(
                    {"idea": idea["id"], "size": out["size"], "questions": out["questions"]}
                )
                print(f"{idea['id']}: size {out['size']}, {len(out['questions'])} questions")
            except Exception as exc:
                results.append({"idea": idea["id"], "error": f"{type(exc).__name__}: {exc}"[:500]})
                print(f"{idea['id']}: FAILED ({type(exc).__name__})")
    finally:
        if engine is not None:
            await engine.dispose()
    return label, results


def write_outputs(
    label: str, ideas: list[dict[str, Any]], results: list[dict[str, Any]], out_dir: Path
) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = f"{date.today().isoformat()}-{slug(label)}"
    by_id = {i["id"]: i for i in ideas}
    md = [f"# M2 question sets: {label}", "", f"Date: {date.today().isoformat()}", ""]
    ok = sum("questions" in r for r in results)
    md += [f"Ideas with questions: {ok} of {len(results)}", ""]
    rows: list[list[str]] = []
    for r in results:
        idea = by_id[r["idea"]]
        md += [f"## {r['idea']}: {_cell(idea['title'])}", "", f"> {_cell(idea['idea_text'])}", ""]
        if "error" in r:
            md += [f"**Failed:** {_cell(r['error'])}", ""]
            continue
        md += [
            f"Size: **{r['size']}** (expected {idea.get('difficulty', '?')})",
            "",
            "| ID | Question | Decision it affects | Suggestions | Default |",
            "|---|---|---|---|---|",
        ]
        for q in r["questions"]:
            md.append(
                f"| {q['id']} | {_cell(q['text'])} | {_cell(q['decision'])} | "
                f"{_cell(' / '.join(q['suggestions']))} | {_cell(q['default'])} |"
            )
            rows.append([r["idea"], q["id"], q["text"], "", "", ""])
        md.append("")
    paths = {
        "md": out_dir / f"{stem}.md",
        "json": out_dir / f"{stem}.json",
        "csv": out_dir / f"{stem}-ratings.csv",
    }
    paths["md"].write_text("\n".join(md))
    paths["json"].write_text(json.dumps({"model": label, "results": results}, indent=1))
    with paths["csv"].open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["idea", "question_id", "question", "rater_1", "rater_2", "notes"])
        w.writerows(rows)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--stub", action="store_true", help="use stub agents (tooling check)")
    parser.add_argument("--out", type=Path, default=RUNS_DIR)
    parser.add_argument(
        "--split", choices=SPLITS, default="held-out", help="ideas to use (default: the 10 scored)"
    )
    args = parser.parse_args(argv)
    ideas = load_ideas(split=args.split)
    label, results = asyncio.run(ask_all(ideas, stub=args.stub))
    paths = write_outputs(f"{label}-{args.split}", ideas, results, args.out)
    for kind, path in paths.items():
        print(f"{kind}: {path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
