"""Briefing stage: merge the draft brief with the user's answers into the final IdeaBrief."""

from __future__ import annotations

from typing import Any

from forge.agents.base import AgentContext, AgentError
from forge.agents.intake import with_sources
from forge.agents.llm import input_documents, json_document, structured_call
from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import ClarificationSet
from forge.intake.validate import provenance_errors


def answers_table(cs: ClarificationSet) -> list[dict[str, str]]:
    by_id = {a.question_id: a for a in cs.answers}
    rows = []
    for q in cs.questions:
        a = by_id.get(q.id)
        rows.append(
            {
                "question_id": q.id,
                "question": q.text,
                "decision": q.decision,
                "answer": a.value if a else q.default,
                "how": "skipped: default used"
                if a is None or a.source == "default"
                else "answered",
            }
        )
    return rows


class MergeAgent:
    name = "merge"

    async def run(self, ctx: AgentContext) -> dict[str, Any]:
        raw = ctx.previous.get(ClarificationSet.KIND)
        if raw is None:
            raise AgentError("merge: the run has no questions and answers")
        cs = ClarificationSet.model_validate(raw)
        sources = [d.text for d in ctx.inputs]
        question_ids = [q.id for q in cs.questions]
        documents = [
            *input_documents(ctx.inputs),
            json_document("Draft brief", cs.draft.model_dump(mode="json")),
            json_document("Questions and answers", answers_table(cs)),
        ]
        brief = await structured_call(
            ctx,
            "merge",
            IdeaBrief,
            "Merge the draft brief with the questions and answers into the final IdeaBrief. "
            "Follow every rule.",
            documents,
            lambda b: provenance_errors(b, sources, question_ids=question_ids, answers=cs.answers),
        )
        return with_sources(brief, ctx).model_dump(mode="json")
