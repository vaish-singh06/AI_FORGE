"""Export every contract's JSON Schema to ``docs/schemas/`` (CI checks it is up to date)."""

from __future__ import annotations

import json
from pathlib import Path

from forge.contracts.registry import CONTRACTS_BY_KIND
from forge.contracts.research import RESEARCH_DATA_CONTRACTS
from forge.contracts.retrieval import DATA_CONTRACTS

DEFAULT_DIR = Path(__file__).resolve().parents[4] / "docs" / "schemas"


def export_schemas(target: Path = DEFAULT_DIR) -> list[Path]:
    target.mkdir(parents=True, exist_ok=True)
    written = []
    for contract in (*CONTRACTS_BY_KIND.values(), *DATA_CONTRACTS, *RESEARCH_DATA_CONTRACTS):
        schema = contract.model_json_schema(mode="validation")
        schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
        schema["$id"] = f"https://forge.local/schemas/{contract.__name__}.schema.json"
        path = target / f"{contract.__name__}.schema.json"
        path.write_text(json.dumps(schema, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        written.append(path)
    return written
