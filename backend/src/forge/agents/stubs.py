"""Stub agents: schema-valid fake output for every stage, so the pipeline runs with no AI."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from forge.agents.base import AgentContext, AgentError, InputDoc
from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import QUESTION_LIMITS, ClarificationSet
from forge.intake.validate import provenance_errors, question_errors
from forge.pipeline.states import RunState


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def stub_content(stage: RunState, title: str) -> dict[str, Any]:
    t = title[:120] or "Untitled"
    match stage:
        case RunState.RESEARCHING:
            return {
                "findings": [
                    {
                        "id": "F-1",
                        "topic": "market",
                        "claim": "(stub) No real research was done in M1.",
                        "sources": [{"url": "https://example.com/", "title": "Example"}],
                    }
                ]
            }
        case RunState.SYNTHESISING:
            return {
                "summary": f"(stub) Dossier for {t}.",
                "competitors": [{"name": "(stub) Competitor", "summary": "placeholder"}],
                "already_exists": False,
                "recommendation": "proceed",
                "finding_ids": ["F-1"],
            }
        case RunState.DESIGNING:
            return {
                "options": [
                    {"id": "OPT-1", "name": "Monolith", "summary": "(stub) one service"},
                    {"id": "OPT-2", "name": "Serverless", "summary": "(stub) functions"},
                ],
                "recommended_option_id": "OPT-1",
            }
        case RunState.DOCUMENTING:
            return {
                "documents": [{"name": "prd", "markdown": f"# PRD (stub)\n\n{t}\n"}],
                "requirements": [
                    {"id": "REQ-1", "text": "(stub) Users can sign in.", "priority": "must"}
                ],
            }
        case RunState.PLANNING:
            return {
                "title": f"Plan for {t}",
                "phases": [
                    {
                        "position": 1,
                        "title": "Foundation",
                        "goal": "(stub) Set up the project.",
                        "acceptance_criteria": [
                            {
                                "code": "AC-1",
                                "text": "(stub) CI is green.",
                                "requirement_ids": ["REQ-1"],
                            }
                        ],
                    }
                ],
            }
        case RunState.PROVISIONING:
            return {
                "services": [
                    {
                        "name": "PostgreSQL",
                        "purpose": "(stub) primary database",
                        "setup_steps": ["(stub) run docker compose"],
                        "env_vars": ["DATABASE_URL"],
                    }
                ]
            }
        case RunState.EXPORTING:
            readme = f"# {t}\n"
            return {
                "files": [{"path": "README.md", "sha256": _sha(readme), "size_bytes": len(readme)}]
            }
    raise ValueError(f"{stage} is not a work stage")


# ---- M2 stages: built from the real inputs and checked by the same validators as real agents.
def _quote(inputs: tuple[InputDoc, ...], fallback: str) -> str:
    text = inputs[0].text if inputs else fallback
    first_line = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return (first_line or "an idea")[:80].strip()


USER_SIZE_REASON = "Set by you"


def stub_clarification(
    title: str, inputs: tuple[InputDoc, ...], size: str | None = None
) -> dict[str, Any]:
    quote = _quote(inputs, title)
    draft = {
        "title": (title or "Untitled")[:200],
        "one_liner": quote,
        "problem": quote,
        "target_users": ["(stub) the people described in the idea"],
        "core_features": [{"name": "(stub) the main feature in the idea", "priority": "must"}],
        "assumptions": ["(stub) no AI ran; values are copied from the idea text"],
        "size": "S",
        "size_reason": "(stub) every stub idea is treated as small",
        "source_material": [d.id for d in inputs][:10],
        "provenance": [
            {"field": "problem", "kind": "stated", "quote": quote},
            {"field": "target_users[0]", "kind": "stated", "quote": quote},
            {"field": "core_features[0].name", "kind": "stated", "quote": quote},
            {"field": "assumptions[0]", "kind": "assumed"},
        ],
    }
    topics = [
        ("Who will use it first?", "who the first users and roles are", ["Students", "Staff"]),
        ("Does it need to work offline?", "whether data must sync offline", ["No", "Yes"]),
        ("Which platform comes first?", "the first client platform", ["Web", "Android"]),
        ("Do users need accounts?", "whether sign-in is needed", ["Yes", "No"]),
        ("Will it take payments?", "whether a payment integration is needed", ["No", "Yes"]),
        ("Should admins approve content?", "whether there is a moderation role", ["No", "Yes"]),
        ("Does it send notifications?", "which notification channels exist", ["Email", "None"]),
        ("How many users at launch?", "the expected scale", ["Under 100", "Over 1000"]),
    ]
    if size:
        draft["size"], draft["size_reason"] = size, USER_SIZE_REASON
    chosen = size or "S"
    topics = topics[: QUESTION_LIMITS[chosen][0]]
    questions = [
        {
            "id": f"Q-{i}",
            "text": f"(stub) {text}",
            "decision": f"(stub) {decision}",
            "suggestions": suggestions,
            "default": suggestions[0],
        }
        for i, (text, decision, suggestions) in enumerate(topics, start=1)
    ]
    return {
        "draft": draft,
        "size": draft["size"],
        "size_reason": draft["size_reason"],
        "questions": questions,
    }


def stub_merge(raw: dict[str, Any]) -> dict[str, Any]:
    cs = ClarificationSet.model_validate(raw)
    brief = cs.draft.model_dump(mode="json")
    by_id = {a.question_id: a for a in cs.answers}
    other: list[str] = []
    provenance = list(brief["provenance"])
    for q in cs.questions:
        answer = by_id.get(q.id)
        value = answer.value if answer else q.default
        kind = "default" if answer is None or answer.source == "default" else "answered"
        provenance.append(
            {"field": f"constraints.other[{len(other)}]", "kind": kind, "question_id": q.id}
        )
        other.append(f"{q.text.removeprefix('(stub) ')} {value}"[:300])
    brief["constraints"] = {**brief.get("constraints", {}), "other": other}
    brief["provenance"] = provenance
    return brief


def _check_m2(
    stage: RunState,
    content: dict[str, Any],
    inputs: tuple[InputDoc, ...],
    asked: ClarificationSet | None = None,
) -> None:
    """The same checks the real agents apply (``agents/intake.py``, ``agents/merge.py``)."""
    sources = [d.text for d in inputs]
    if stage is RunState.CLARIFYING:
        cs = ClarificationSet.model_validate(content)
        errors = provenance_errors(cs.draft, sources) + question_errors(cs.questions, cs.size)
    else:
        brief = IdeaBrief.model_validate(content)
        errors = provenance_errors(
            brief,
            sources,
            question_ids=[q.id for q in asked.questions] if asked else (),
            answers=asked.answers if asked else (),
        )
    if errors:  # pragma: no cover - guards against the stubs drifting from the rules
        raise AgentError(f"stub broke the M2 rules: {errors}")


class StubAgent:
    def __init__(self, stage: RunState) -> None:
        self.stage = stage
        self.name = f"stub_{stage.value.lower()}"

    async def run(self, ctx: AgentContext) -> dict[str, Any]:
        if ctx.settings.stub_stage_delay_s:
            await asyncio.sleep(ctx.settings.stub_stage_delay_s)
        if self.stage.value in ctx.settings.stub_fail_stages:
            raise AgentError(f"{self.name}: forced failure (STUB_FAIL_STAGES)")
        asked: ClarificationSet | None = None
        if self.stage is RunState.CLARIFYING:
            content = stub_clarification(ctx.project_title, ctx.inputs, ctx.size_override)
        elif self.stage is RunState.BRIEFING:
            raw = ctx.previous.get(ClarificationSet.KIND)
            if raw is None:
                raise AgentError(f"{self.name}: the run has no questions and answers")
            asked = ClarificationSet.model_validate(raw)
            content = stub_merge(raw)
        else:
            return stub_content(self.stage, ctx.project_title)
        _check_m2(self.stage, content, ctx.inputs, asked)
        return content
