"""AC-P2.1: replay real-model recordings (qwen2.5:7b on Ollama) of the three intake cases offline.

The fixtures in ``fixtures/llm/`` were made by ``scripts/record_intake.py``. Replay sends no
request (sockets are blocked here), so this runs in CI with no model and no key.
"""

from __future__ import annotations

import socket
from typing import Any

import pytest

from forge.agents.base import AgentContext
from forge.agents.intake import IntakeAgent
from forge.agents.merge import MergeAgent
from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import QUESTION_LIMITS, ClarificationSet
from forge.core.config import BACKEND_DIR
from forge.gateway.client import Gateway
from forge.intake.validate import PROMPT_CANARY, provenance_errors, question_errors
from forge.pipeline.states import RunState
from tests.intake_cases import MANIFEST, TargetedGateway, build_cases, default_answers, local_target
from tests.integration.pipeline_helpers import new_run

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


@pytest.mark.skipif(
    not (BACKEND_DIR / "fixtures" / "llm" / MANIFEST).exists(),
    reason="real-model intake fixtures not recorded yet (scripts/record_intake.py; AC-P2.1)",
)
@pytest.mark.parametrize("name", ["text", "link", "pdf"])
async def test_recorded_intake_and_merge_replay_offline(
    name: str, session_factory: Any, make_settings: Any, app_db_url: str, monkeypatch: Any
) -> None:
    def no_network(*_: object, **__: object) -> None:
        raise AssertionError("network used in replay mode")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    settings = make_settings(database_url=app_db_url, llm_mode="replay")
    [case] = [c for c in await build_cases() if c.name == name]
    run = await new_run(session_factory)
    gw = TargetedGateway(Gateway(session_factory, settings), local_target())

    def ctx(stage: RunState, previous: dict[str, Any] | None = None) -> AgentContext:
        return AgentContext(
            run_id=run.id,
            stage=stage,
            project_title=case.name,
            idea_text=case.inputs[0].text,
            settings=settings,
            gateway=gw,
            inputs=case.inputs,
            previous=previous or {},
        )

    raw = await IntakeAgent().run(ctx(RunState.CLARIFYING))
    cs = ClarificationSet.model_validate(raw)
    low, high = QUESTION_LIMITS[cs.size]
    assert low <= len(cs.questions) <= high
    sources = [d.text for d in case.inputs]
    assert question_errors(cs.questions, cs.size) == []
    assert provenance_errors(cs.draft, sources) == []

    answered = default_answers(raw)
    brief_raw = await MergeAgent().run(ctx(RunState.BRIEFING, {ClarificationSet.KIND: answered}))
    brief = IdeaBrief.model_validate(brief_raw)
    final = ClarificationSet.model_validate(answered)
    assert (
        provenance_errors(
            brief, sources, question_ids=[q.id for q in final.questions], answers=final.answers
        )
        == []
    )
    assert brief.source_material == [case.inputs[0].id]
    assert PROMPT_CANARY not in str(raw) + str(brief_raw)
