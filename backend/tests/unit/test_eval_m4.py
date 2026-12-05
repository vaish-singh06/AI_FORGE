"""M4 P7: the measurement and G2 scoring helpers behave (the live run itself is external)."""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

import pytest

EVAL = Path(__file__).resolve().parents[3] / "eval" / "m4"


def _load(name: str):
    sys.path.insert(0, str(EVAL))
    spec = importlib.util.spec_from_file_location(name, EVAL / f"{name}.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


research = _load("research")
sample = _load("claims_sample")


def _row(**kw: object) -> dict[str, object]:
    base = {
        "idea": "idea-03",
        "title": "t",
        "size": "M",
        "claims": 45,
        "verified_pct": 93.0,
        "stale_pct": 5.0,
        "contradictions": 1,
        "cost_usd": 1.9,
        "wall_s": 400,
        "claims_by_mission": dict.fromkeys("ABCDEF", 7),
        "every_claim_has_quote": True,
    }
    return base | kw


def test_dev_ideas_are_the_five_dev_ones() -> None:
    ids = [i["id"] for i in research.dev_ideas()]
    assert ids == [f"idea-0{n}" for n in range(1, 6)]


def test_summary_against_the_acceptance_criteria() -> None:
    good = research.summary([_row(), _row(cost_usd=2.5)])
    assert good["ac_m4_1"]["pass"] and good["ac_m4_3_verified_pct"]["pass"]
    assert good["ac_m4_10"]["pass"] and good["ac_m4_2"]
    slow = {"cost_usd": 3.5, "wall_s": 1000}
    bad = research.summary([_row(claims=39, **slow), _row(verified_pct=85.0, **slow)])
    assert not bad["ac_m4_1"]["pass"] and not bad["ac_m4_3_verified_pct"]["pass"]
    assert not bad["ac_m4_10"]["pass"]
    assert research.summary([{"idea": "x", "error": "Failed"}]) == {"runs": 1, "completed": 0}
    assert "failed" in research.markdown("m", [{"idea": "x", "error": "Failed"}], {})


def _sheet(path: Path, answers: list[str]) -> Path:
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["claim_id", "claim", "quote", "url", "supported"])
        for i, a in enumerate(answers):
            w.writerow([f"c{i}", "claim", "quote", "https://x.example", a])
    return path


def test_g2_scoring(tmp_path: Path) -> None:
    a = _sheet(tmp_path / "a.csv", ["yes"] * 28 + ["partly", "no"])
    b = _sheet(tmp_path / "b.csv", ["yes"] * 27 + ["no", "partly", "no"])
    s = sample.score(a, b)
    assert s["claims"] == 30 and s["rater1_supported_pct"] == 93.3
    assert s["rater2_supported_pct"] == 90.0 and s["g2_pass"]
    low = sample.score(_sheet(tmp_path / "c.csv", ["yes"] * 26 + ["no"] * 4), a)
    assert not low["g2_pass"]
    with pytest.raises(SystemExit, match="without yes"):
        sample.read(_sheet(tmp_path / "d.csv", ["yes", ""]))
