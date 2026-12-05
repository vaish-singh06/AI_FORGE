"""Stub agents: schema-valid fake output for every stage, so the pipeline runs with no AI."""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

from forge.agents.base import AgentContext, AgentError
from forge.pipeline.states import RunState


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _stub_brief(title: str) -> dict[str, Any]:
    return {
        "title": title,
        "one_liner": f"(stub) {title}",
        "problem": f"(stub) Problem statement for: {title}",
        "target_users": ["(stub) primary users"],
        "core_features": [{"name": "(stub) core feature", "priority": "must"}],
        "assumptions": ["(stub) no AI ran; every value is assumed"],
        "size": "S",
        "size_reason": "(stub) a small idea",
        "provenance": [{"field": "problem", "kind": "assumed"}],
    }


def stub_content(stage: RunState, title: str) -> dict[str, Any]:
    t = title[:120] or "Untitled"
    match stage:
        case RunState.CLARIFYING:
            return {
                "draft": _stub_brief(t),
                "size": "S",
                "size_reason": "(stub) a small idea",
                "questions": [
                    {
                        "id": f"Q-{i}",
                        "text": f"(stub) Question {i} about {t[:60]}?",
                        "decision": f"(stub) design decision {i}",
                        "suggestions": ["Yes", "No"],
                        "default": "Yes",
                    }
                    for i in range(1, 4)
                ],
            }
        case RunState.BRIEFING:
            return _stub_brief(t)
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


class StubAgent:
    def __init__(self, stage: RunState) -> None:
        self.stage = stage
        self.name = f"stub_{stage.value.lower()}"

    async def run(self, ctx: AgentContext) -> dict[str, Any]:
        if ctx.settings.stub_stage_delay_s:
            await asyncio.sleep(ctx.settings.stub_stage_delay_s)
        if self.stage.value in ctx.settings.stub_fail_stages:
            raise AgentError(f"{self.name}: forced failure (STUB_FAIL_STAGES)")
        return stub_content(self.stage, ctx.project_title)


def get_agent(stage: RunState) -> StubAgent:
    """M1 uses stubs for every stage; M2+ replaces entries with real agents."""
    return StubAgent(stage)
