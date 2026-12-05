"""M2 P5 (AC-P5.1): the question-rating scorer and the duplicate check."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest

EVAL = Path(__file__).resolve().parents[3] / "eval" / "m2"


def _load(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(f"eval_m2_{name}", EVAL / f"{name}.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


score = _load("score")


def test_usefulness_needs_both_raters_and_kappa_is_computed() -> None:
    rows = [
        {"rater_1": "y", "rater_2": "y"},
        {"rater_1": "y", "rater_2": "n"},
        {"rater_1": "n", "rater_2": "n"},
        {"rater_1": "yes", "rater_2": "YES"},
        {"rater_1": "", "rater_2": "y"},
    ]
    s = score.score(rows)
    assert s["rated_by_both"] == 4 and s["unrated"] == 1
    assert s["useful_combined"] == pytest.approx(0.5)
    assert s["useful_rater_1"] == pytest.approx(0.75)
    assert s["agreement"] == pytest.approx(0.75)
    assert s["kappa"] == pytest.approx(0.5)
    assert score.kappa([]) is None
    assert score.kappa([(True, True), (True, True)]) == 1.0


def test_duplicate_check_flags_questions_answered_by_the_idea() -> None:
    idea = "Students book oscilloscopes and 3D printers; lab assistants approve each booking."
    questions = [
        {"id": "Q-1", "text": "Do lab assistants approve each booking of the printers?"},
        {"id": "Q-2", "text": "Should students get reminders by email or SMS?"},
        {"id": "Q-3", "text": "Should students get reminders by email or SMS too?"},
    ]
    flags = score.duplicate_flags(idea, questions)
    assert any(f.startswith("Q-1:") and "already be answered" in f for f in flags)
    assert not any(f.startswith("Q-2:") and "idea text" in f for f in flags)
    assert "Q-3: nearly the same as Q-2" in flags


def test_stub_run_writes_report_json_and_sheet(tmp_path: Path) -> None:
    questions = _load("questions")
    ideas = questions.load_ideas()
    assert len(ideas) >= 10
    import asyncio

    label, results = asyncio.run(questions.ask_all(ideas[:2], stub=True))
    results.append({"idea": ideas[2]["id"], "error": "LLMError: | pipe\nnewline"})
    paths = questions.write_outputs(label, ideas, results, tmp_path)
    md = paths["md"].read_text()
    assert "Ideas with questions: 2 of 3" in md and "**Failed:** LLMError: \\| pipe newline" in md
    assert json.loads(paths["json"].read_text())["model"] == "stub"
    sheet = paths["csv"].read_text().splitlines()
    assert sheet[0] == "idea,question_id,question,rater_1,rater_2,notes"
    assert len(sheet) == 1 + 6  # 3 questions per stub idea, failed idea has none


def test_splits_select_the_scored_ideas() -> None:
    questions = _load("questions")
    held = questions.load_ideas(split="held-out")
    dev = questions.load_ideas(split="dev")
    assert (len(held), len(dev)) == (10, 5)
    assert not {i["id"] for i in held} & {i["id"] for i in dev}
    assert len(questions.load_ideas()) == 15
    with pytest.raises(SystemExit):
        questions.load_ideas(split="train")
