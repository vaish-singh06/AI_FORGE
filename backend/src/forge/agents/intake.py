"""Clarifying stage: the intake agent drafts the brief, the interviewer asks questions (M2 P2)."""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from forge.agents.base import AgentContext
from forge.agents.llm import input_documents, json_document, structured_call
from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import QUESTION_LIMITS, ClarificationSet, Question
from forge.intake.validate import provenance_errors, question_errors


class QuestionList(BaseModel):
    """What the interviewer returns; the server adds the draft and size around it."""

    model_config = ConfigDict(extra="forbid")
    questions: Annotated[list[Question], Field(min_length=1, max_length=15)]


class ModelBrief(IdeaBrief):
    """What the model returns. ``source_material`` is FORGE's to set, so whatever the model puts
    there is accepted here and discarded by ``with_sources``."""

    source_material: list[Any] = Field(default_factory=list)


def with_sources(brief: IdeaBrief, ctx: AgentContext) -> IdeaBrief:
    """``source_material`` is set by FORGE (input ids), never by the model."""
    data = brief.model_dump(mode="json")
    data["source_material"] = [d.id for d in ctx.inputs][:10]
    return IdeaBrief.model_validate(data)


class IntakeAgent:
    name = "intake"

    async def run(self, ctx: AgentContext) -> dict[str, Any]:
        sources = [d.text for d in ctx.inputs]
        documents = input_documents(ctx.inputs)
        raw_draft = await structured_call(
            ctx,
            "intake",
            ModelBrief,
            "Draft the IdeaBrief for the idea in the documents. Follow every rule.",
            documents,
            lambda brief: provenance_errors(brief, sources),
        )
        draft = with_sources(raw_draft, ctx)
        low, high = QUESTION_LIMITS[draft.size]
        questions = await structured_call(
            ctx,
            "interviewer",
            QuestionList,
            f"The idea is size {draft.size}. Ask between {low} and {high} questions "
            "about the draft brief in the document. Follow every rule.",
            [json_document("Draft brief", draft.model_dump(mode="json"))],
            lambda out: question_errors(out.questions, draft.size),
        )
        result = ClarificationSet(
            draft=draft,
            size=draft.size,
            size_reason=draft.size_reason,
            questions=questions.questions,
        )
        return result.model_dump(mode="json")
