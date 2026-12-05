"""ClarificationSet v1.0: draft brief, proposed size and the interview questions (M2)."""

from __future__ import annotations

from typing import Annotated, ClassVar, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from forge.contracts.base import Contract
from forge.contracts.brief import IdeaBrief, Short, Size

QuestionId = Annotated[str, Field(pattern=r"^Q-\d{1,2}$")]
Answer = Annotated[str, Field(min_length=1, max_length=2000)]


class _Part(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class Question(_Part):
    id: QuestionId
    text: Annotated[str, Field(min_length=5, max_length=500)]
    #: The design decision the answer changes (AC-M2.3), e.g. "whether we need real-time sync".
    decision: Annotated[str, Field(min_length=5, max_length=300)]
    suggestions: Annotated[list[Short], Field(min_length=2, max_length=4)]
    default: Short
    allow_free_text: bool = True


class AnswerRecord(_Part):
    question_id: QuestionId
    source: Literal["choice", "text", "default"]
    value: Answer


class ClarificationSet(Contract):
    KIND: ClassVar[str] = "clarification_set"
    schema_version: Literal["1.0"] = "1.0"

    draft: IdeaBrief
    size: Size
    size_reason: Short
    questions: Annotated[list[Question], Field(min_length=1, max_length=15)]
    answers: Annotated[list[AnswerRecord], Field(max_length=15)] = []

    @model_validator(mode="after")
    def _consistent(self) -> ClarificationSet:
        ids = [q.id for q in self.questions]
        if len(set(ids)) != len(ids):
            raise ValueError("question ids must be unique")
        unknown = {a.question_id for a in self.answers} - set(ids)
        if unknown:
            raise ValueError(f"answers for unknown questions: {sorted(unknown)}")
        return self


#: Question count rules (D8, AC-M2.2): checked by the server, not left to the model.
QUESTION_LIMITS: dict[str, tuple[int, int]] = {"S": (3, 5), "M": (8, 15), "L": (8, 15)}
