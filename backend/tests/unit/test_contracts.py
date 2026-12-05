"""M1 P2: contracts are versioned, strict and exported as JSON Schema."""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from forge.contracts.registry import (
    CONTRACTS_BY_KIND,
    STAGE_CONTRACTS,
    UnknownArtifactKindError,
    validate_artifact,
)
from forge.contracts.research import RESEARCH_DATA_CONTRACTS
from forge.contracts.schemas import DEFAULT_DIR, export_schemas

BRIEF = {
    "title": "Hostel bills",
    "one_liner": "Split mess bills",
    "problem": "Roommates argue about who paid.",
    "target_users": ["hostel students"],
    "core_features": [{"name": "Add a bill", "priority": "must"}],
    "size": "S",
    "size_reason": "One small app",
}
QUESTION = {
    "id": "Q-1",
    "text": "Do roommates pay online?",
    "decision": "whether to integrate UPI",
    "suggestions": ["Yes", "No"],
    "default": "Yes",
}

MINIMAL = {
    "idea_brief": BRIEF,
    "clarification_set": {
        "draft": BRIEF,
        "size": "S",
        "size_reason": "small",
        "questions": [QUESTION],
    },
    "intake_brief": {"problem": "p", "target_users": ["students"], "goals": ["g"]},
    "research_findings": {"size": "S", "scouts": [], "totals": {}, "claim_ids": []},
    "research_dossier": {"summary": "s", "already_exists": False, "recommendation": "proceed"},
    "design_options": {
        "options": [{"id": "OPT-1", "name": "n", "summary": "s"}],
        "recommended_option_id": "OPT-1",
    },
    "document_suite": {"documents": [{"name": "prd", "markdown": "# PRD"}]},
    "implementation_plan": {
        "title": "t",
        "phases": [
            {
                "position": 1,
                "title": "t",
                "goal": "g",
                "acceptance_criteria": [{"code": "AC-1", "text": "x"}],
            }
        ],
    },
    "service_runbook": {"services": []},
    "export_manifest": {"files": [{"path": "README.md", "sha256": "0" * 64, "size_bytes": 1}]},
}


def test_every_kind_has_a_minimal_example() -> None:
    assert set(MINIMAL) == set(CONTRACTS_BY_KIND)


@pytest.mark.parametrize("kind", sorted(MINIMAL))
def test_minimal_content_validates_and_has_version(kind: str) -> None:
    parsed = validate_artifact(kind, MINIMAL[kind])
    expected = "1.0" if kind in {"idea_brief", "clarification_set", "research_findings"} else "0.1"
    assert parsed.schema_version == expected  # type: ignore[attr-defined]


@pytest.mark.parametrize("kind", sorted(MINIMAL))
def test_unknown_fields_rejected(kind: str) -> None:  # AC-P2.1
    with pytest.raises(ValidationError, match="extra"):
        validate_artifact(kind, {**MINIMAL[kind], "injected": True})


@pytest.mark.parametrize("kind", sorted(MINIMAL))
def test_wrong_schema_version_rejected(kind: str) -> None:
    with pytest.raises(ValidationError):
        validate_artifact(kind, {**MINIMAL[kind], "schema_version": "9.9"})


def test_unknown_kind() -> None:
    with pytest.raises(UnknownArtifactKindError):
        validate_artifact("mystery", {})


def test_identifier_and_env_var_patterns_enforced() -> None:
    bad = {**MINIMAL["design_options"], "recommended_option_id": "opt one"}
    with pytest.raises(ValidationError):
        validate_artifact("design_options", bad)
    with pytest.raises(ValidationError):
        validate_artifact(
            "service_runbook", {"services": [{"name": "x", "purpose": "y", "env_vars": ["a b"]}]}
        )


def test_committed_schemas_are_up_to_date(tmp_path: Path) -> None:  # AC-P2.2 / AC-M1.9
    fresh = {p.name: p.read_text() for p in export_schemas(tmp_path)}
    committed = {p.name: p.read_text() for p in DEFAULT_DIR.glob("*.schema.json")}
    assert fresh == committed, "run: make schemas"
    assert len(CONTRACTS_BY_KIND) == len(STAGE_CONTRACTS) + 1  # + legacy
    # + M3 SearchResult, Snapshot, Paragraph; + M4 model-output and API contracts (unversioned:
    # they are never stored as artifacts).
    assert len(fresh) == len(CONTRACTS_BY_KIND) + 3 + len(RESEARCH_DATA_CONTRACTS)
    unversioned = {f"{c.__name__}.schema.json" for c in RESEARCH_DATA_CONTRACTS}
    for name, text in fresh.items():
        schema = json.loads(text)
        assert schema["additionalProperties"] is False
        if name not in unversioned:
            assert schema["properties"]["schema_version"]["const"] in {"0.1", "1.0"}
