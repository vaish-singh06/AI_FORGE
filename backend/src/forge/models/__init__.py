"""ORM models. Importing this package registers every table on ``Base.metadata``."""

from forge.models.artifacts import Artifact, ArtifactVersion
from forge.models.evidence import (
    Claim,
    ClaimSource,
    Contradiction,
    ResearchMission,
    RunSource,
    SearchCall,
    Snapshot,
    SnapshotParagraph,
    Source,
)
from forge.models.gates import GateDecision
from forge.models.inputs import RunInput
from forge.models.llm import LLMCall
from forge.models.planning import AcceptanceCriterion, Export, Phase, Plan, ServiceRequirement
from forge.models.projects import Job, Project, Run, RunEvent
from forge.models.providers import ProviderCredential
from forge.models.users import LoginAttempt, Session, User

__all__ = [
    "AcceptanceCriterion",
    "Artifact",
    "ArtifactVersion",
    "Claim",
    "ClaimSource",
    "Contradiction",
    "Export",
    "GateDecision",
    "Job",
    "LLMCall",
    "LoginAttempt",
    "Phase",
    "Plan",
    "Project",
    "ProviderCredential",
    "ResearchMission",
    "Run",
    "RunEvent",
    "RunInput",
    "RunSource",
    "SearchCall",
    "ServiceRequirement",
    "Session",
    "Snapshot",
    "SnapshotParagraph",
    "Source",
    "User",
]
