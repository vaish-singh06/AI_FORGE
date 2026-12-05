"""IdeaBrief v1.0: the confirmed, structured idea every later stage builds on (M2, ADR-013)."""

from __future__ import annotations

from typing import Annotated, Any, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from forge.contracts.base import Contract

Short = Annotated[str, Field(min_length=1, max_length=300)]
Text = Annotated[str, Field(min_length=1, max_length=4000)]
Size = Literal["S", "M", "L"]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


def _items(max_len: int, *, min_len: int = 0) -> Any:
    return Field(default_factory=list, min_length=min_len, max_length=max_len)


class Feature(_Part):
    name: Short
    description: Annotated[str, Field(max_length=1000)] = ""
    priority: Literal["must", "should", "could", "wont"]


class Constraints(_Part):
    budget: Annotated[str, Field(max_length=300)] | None = None
    deadline: Annotated[str, Field(max_length=300)] | None = None
    team_skills: Annotated[list[Short], _items(20)]
    preferred_stack: Annotated[list[Short], _items(20)]
    platforms: Annotated[list[Short], _items(10)]
    other: Annotated[list[Short], _items(20)]


class Provenance(_Part):
    """Where a brief value came from (D9). ``stated`` values carry a quote from the input."""

    #: e.g. ``problem``, ``target_users[0]``, ``core_features[1].name``, ``constraints.other[2]``
    field: Annotated[
        str,
        Field(pattern=r"^[a-z_]+(\[\d{1,3}\])?(\.[a-z_]+(\[\d{1,3}\])?)?$", max_length=80),
    ]
    kind: Literal["stated", "answered", "default", "assumed"]
    quote: Annotated[str, Field(max_length=500)] | None = None
    question_id: Annotated[str, Field(pattern=r"^Q-\d{1,2}$")] | None = None

    @model_validator(mode="after")
    def _evidence(self) -> Provenance:
        if self.kind == "stated" and not self.quote:
            raise ValueError("a 'stated' value needs a quote from the input")
        if self.kind in {"answered", "default"} and not self.question_id:
            raise ValueError(f"an '{self.kind}' value needs the question id")
        return self


class IdeaBrief(Contract):
    KIND: ClassVar[str] = "idea_brief"
    schema_version: Literal["1.0"] = "1.0"

    title: Annotated[str, Field(min_length=1, max_length=200)]
    one_liner: Short
    problem: Text
    target_users: Annotated[list[Short], _items(20, min_len=1)]
    jobs_to_be_done: Annotated[list[Short], _items(30)]
    core_features: Annotated[list[Feature], _items(40, min_len=1)]
    non_goals: Annotated[list[Short], _items(30)]
    constraints: Constraints = Field(default_factory=lambda: Constraints.model_validate({}))
    success_metrics: Annotated[list[Short], _items(20)]
    assumptions: Annotated[list[Short], _items(40)]
    open_questions: Annotated[list[Short], _items(40)]
    size: Size
    size_reason: Short
    source_material: Annotated[list[Annotated[str, Field(max_length=64)]], _items(10)]
    provenance: Annotated[list[Provenance], _items(200)]
