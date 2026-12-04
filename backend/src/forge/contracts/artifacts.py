"""One contract per stage artifact. Skeleton depth in M1; later milestones bump versions."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

from forge.contracts.base import Contract, Identifier, LongText, ShortText


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


# ---- Clarifying -------------------------------------------------------------------------
class ClarifyingQuestion(_Part):
    question: ShortText
    answer: Annotated[str, Field(max_length=2000)] | None = None


class IntakeBrief(Contract):
    KIND: ClassVar[str] = "intake_brief"
    schema_version: Literal["0.1"] = "0.1"
    problem: LongText
    target_users: Annotated[list[ShortText], Field(min_length=1, max_length=20)]
    goals: Annotated[list[ShortText], Field(min_length=1, max_length=20)]
    constraints: Annotated[list[ShortText], Field(max_length=30)] = []
    questions: Annotated[list[ClarifyingQuestion], Field(max_length=20)] = []


# ---- Researching ------------------------------------------------------------------------
class SourceRef(_Part):
    url: HttpUrl
    title: ShortText | None = None
    cited_text: Annotated[str, Field(max_length=5000)] | None = None


class Finding(_Part):
    id: Identifier
    topic: ShortText
    claim: LongText
    sources: Annotated[list[SourceRef], Field(max_length=20)] = []


class ResearchFindings(Contract):
    KIND: ClassVar[str] = "research_findings"
    schema_version: Literal["0.1"] = "0.1"
    findings: Annotated[list[Finding], Field(max_length=500)]


# ---- Synthesising -----------------------------------------------------------------------
class Competitor(_Part):
    name: ShortText
    summary: ShortText
    free: bool | None = None


class ResearchDossier(Contract):
    KIND: ClassVar[str] = "research_dossier"
    schema_version: Literal["0.1"] = "0.1"
    summary: LongText
    competitors: Annotated[list[Competitor], Field(max_length=50)] = []
    already_exists: bool
    recommendation: Literal["proceed", "pivot", "stop"]
    finding_ids: Annotated[list[Identifier], Field(max_length=500)] = []


# ---- Designing --------------------------------------------------------------------------
class DesignOption(_Part):
    id: Identifier
    name: ShortText
    summary: LongText
    pros: Annotated[list[ShortText], Field(max_length=20)] = []
    cons: Annotated[list[ShortText], Field(max_length=20)] = []


class DesignOptions(Contract):
    KIND: ClassVar[str] = "design_options"
    schema_version: Literal["0.1"] = "0.1"
    options: Annotated[list[DesignOption], Field(min_length=1, max_length=5)]
    recommended_option_id: Identifier


# ---- Documenting ------------------------------------------------------------------------
class Requirement(_Part):
    id: Identifier
    text: LongText
    priority: Literal["must", "should", "could"]


class Document(_Part):
    name: Literal["prd", "architecture", "data_model", "api", "security", "test_strategy"]
    markdown: Annotated[str, Field(min_length=1, max_length=200_000)]


class DocumentSuite(Contract):
    KIND: ClassVar[str] = "document_suite"
    schema_version: Literal["0.1"] = "0.1"
    documents: Annotated[list[Document], Field(min_length=1, max_length=10)]
    requirements: Annotated[list[Requirement], Field(max_length=500)] = []


# ---- Planning ---------------------------------------------------------------------------
class AcceptanceCriterionItem(_Part):
    code: Identifier
    text: LongText
    requirement_ids: Annotated[list[Identifier], Field(max_length=50)] = []


class PlanPhase(_Part):
    position: Annotated[int, Field(ge=1, le=100)]
    title: ShortText
    goal: LongText
    acceptance_criteria: Annotated[
        list[AcceptanceCriterionItem], Field(min_length=1, max_length=50)
    ]


class ImplementationPlan(Contract):
    KIND: ClassVar[str] = "implementation_plan"
    schema_version: Literal["0.1"] = "0.1"
    title: ShortText
    phases: Annotated[list[PlanPhase], Field(min_length=1, max_length=100)]


# ---- Provisioning -----------------------------------------------------------------------
class ServiceItem(_Part):
    name: ShortText
    purpose: ShortText
    setup_steps: Annotated[list[ShortText], Field(max_length=50)] = []
    env_vars: Annotated[
        list[Annotated[str, Field(pattern=r"^[A-Z][A-Z0-9_]*$")]], Field(max_length=50)
    ] = []


class ServiceRunbook(Contract):
    KIND: ClassVar[str] = "service_runbook"
    schema_version: Literal["0.1"] = "0.1"
    services: Annotated[list[ServiceItem], Field(max_length=50)]


# ---- Exporting --------------------------------------------------------------------------
class ExportFile(_Part):
    path: Annotated[str, Field(pattern=r"^[A-Za-z0-9_\-./]+$", max_length=300)]
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    size_bytes: Annotated[int, Field(ge=0)]


class ExportManifest(Contract):
    KIND: ClassVar[str] = "export_manifest"
    schema_version: Literal["0.1"] = "0.1"
    files: Annotated[list[ExportFile], Field(min_length=1, max_length=1000)]
