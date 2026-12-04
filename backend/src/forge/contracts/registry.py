"""Which contract each work stage produces, and validation by kind."""

from __future__ import annotations

from typing import Any

from forge.contracts.artifacts import (
    DesignOptions,
    DocumentSuite,
    ExportManifest,
    ImplementationPlan,
    IntakeBrief,
    ResearchDossier,
    ResearchFindings,
    ServiceRunbook,
)
from forge.contracts.base import Contract
from forge.pipeline.states import WORK_STAGES, RunState

STAGE_CONTRACTS: dict[RunState, type[Contract]] = {
    RunState.CLARIFYING: IntakeBrief,
    RunState.RESEARCHING: ResearchFindings,
    RunState.SYNTHESISING: ResearchDossier,
    RunState.DESIGNING: DesignOptions,
    RunState.DOCUMENTING: DocumentSuite,
    RunState.PLANNING: ImplementationPlan,
    RunState.PROVISIONING: ServiceRunbook,
    RunState.EXPORTING: ExportManifest,
}
if set(STAGE_CONTRACTS) != WORK_STAGES:
    raise RuntimeError("every work stage needs exactly one contract")

CONTRACTS_BY_KIND: dict[str, type[Contract]] = {c.KIND: c for c in STAGE_CONTRACTS.values()}


class UnknownArtifactKindError(KeyError):
    pass


def validate_artifact(kind: str, data: dict[str, Any]) -> Contract:
    """Parse ``data`` with the contract registered for ``kind`` (raises on any mismatch)."""
    try:
        model = CONTRACTS_BY_KIND[kind]
    except KeyError as exc:
        raise UnknownArtifactKindError(kind) from exc
    return model.model_validate(data)
