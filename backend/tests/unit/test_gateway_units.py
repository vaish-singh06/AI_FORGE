"""M1 P5: pricing, prompt loading and fixture hashing (no database, no network)."""

from decimal import Decimal
from pathlib import Path

import pytest

from forge.gateway import fixtures
from forge.gateway.errors import ReplayMissingError
from forge.gateway.pricing import TokenUsage, cost_of, worst_case_cost
from forge.gateway.prompts import PromptError, load_prompt
from forge.gateway.providers.catalog import KNOWN_PRICES

OPUS = KNOWN_PRICES[("anthropic", "claude-opus-5-5")]
REAL_PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (TokenUsage(1_000_000, 0), Decimal("5.000000")),
        (TokenUsage(0, 1_000_000), Decimal("25.000000")),
        (TokenUsage(1000, 2000, 3000, 4000), Decimal("0.081500")),
        (TokenUsage(1, 1), Decimal("0.000030")),
        (TokenUsage(), Decimal("0.000000")),
    ],
)
def test_cost_of_opus(usage: TokenUsage, expected: Decimal) -> None:
    # e.g. 1000*5 + 2000*25 + 3000*0.50 (cache read) + 4000*6.25 (cache write) = 81500 / 1e6
    assert cost_of(OPUS, usage) == expected


def test_worst_case_is_an_upper_bound() -> None:
    estimate = worst_case_cost(OPUS, input_chars=3000, max_tokens=1000)
    actual = cost_of(OPUS, TokenUsage(input_tokens=750, output_tokens=1000))
    assert estimate > actual
    assert isinstance(estimate, Decimal)


def test_every_stage_prompt_loads() -> None:
    for agent in ("researcher", "synthesiser", "designer", "documenter",
                  "planner", "provisioner", "exporter", "smoke"):  # fmt: skip
        prompt = load_prompt(REAL_PROMPTS, agent)
        assert prompt.meta.version == "0.1.0"
        assert "untrusted" in prompt.system or agent == "smoke"
    for agent in ("intake", "interviewer", "merge"):  # M2
        prompt = load_prompt(REAL_PROMPTS, agent)
        assert prompt.meta.version.split(".")[0] == "1"
        assert "untrusted data" in prompt.system
        assert "FORGE-PROMPT-CANARY" in prompt.system


def _write(tmp: Path, name: str, body: str) -> Path:
    (tmp / f"{name}.md").write_text(body)
    return tmp


@pytest.mark.parametrize(
    ("agent", "body", "error"),
    [
        ("../etc", "", "invalid agent name"),
        ("missing", None, "no prompt file"),
        ("nofm", "just text", "front matter"),
        # Prompts may not pin a model: the model is the user's choice (ADR-012).
        ("pinned", "---\nversion: 1.0.0\nmodel: gpt-9\nmax_tokens: 10\n---\nhi", "model"),
        (
            "extra",
            "---\nversion: 1.0.0\nmax_tokens: 10\nx: 1\n---\nhi",
            "x",
        ),
        ("empty", "---\nversion: 1.0.0\nmax_tokens: 10\n---\n  ", "empty"),
    ],
)
def test_prompt_errors(tmp_path: Path, agent: str, body: str | None, error: str) -> None:
    if body is not None:
        _write(tmp_path, agent, body)
    with pytest.raises((PromptError, ValueError), match=error):
        load_prompt(tmp_path, agent)


def test_request_hash_is_stable_and_order_independent() -> None:
    a = fixtures.request_hash({"b": 1, "a": [1, 2], "c": {"y": 1, "x": 2}})
    b = fixtures.request_hash({"c": {"x": 2, "y": 1}, "a": [1, 2], "b": 1})
    assert a == b
    assert a != fixtures.request_hash({"b": 1, "a": [2, 1], "c": {"y": 1, "x": 2}})


def test_fixture_roundtrip_and_missing(tmp_path: Path) -> None:
    digest = "a" * 64
    resp = fixtures.RecordedResponse("héllo", "end", "any-model", TokenUsage(1, 2, 3, 4))
    fixtures.save(tmp_path, digest, "0.1.0", resp)
    assert fixtures.load(tmp_path, digest) == resp
    with pytest.raises(ReplayMissingError, match="LLM_MODE=record"):
        fixtures.load(tmp_path, "b" * 64)
    with pytest.raises(ValueError, match="invalid request hash"):
        fixtures.load(tmp_path, "../../etc/passwd")
