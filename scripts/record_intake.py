"""M2 P2 (AC-P2.1): record the intake, interviewer and merge agents against a real local model.

Needs the local-llm profile (Ollama) with ``qwen2.5:7b`` pulled. Run from ``backend/``:

    uv run --env-file ../.env python ../scripts/record_intake.py

For each case in ``tests/intake_cases.py`` (text, link, PDF) it runs Clarifying (draft brief and
questions) and Briefing (merge with every default accepted) in ``record`` mode, checks the outputs
against the contracts and validators, then replays everything with outbound sockets blocked and
checks the outputs are identical. Fixtures go to backend/fixtures/llm/ (no key: local model).
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import sys
from pathlib import Path
from typing import Any, NoReturn

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from tests.intake_cases import (
    MANIFEST,
    TargetedGateway,
    build_cases,
    default_answers,
    local_target,
)

from forge.agents.base import AgentContext
from forge.agents.intake import IntakeAgent
from forge.agents.merge import MergeAgent
from forge.contracts.brief import IdeaBrief
from forge.contracts.clarification import ClarificationSet
from forge.core.config import LLMMode, get_settings
from forge.db.session import create_engine, create_session_factory
from forge.gateway.client import Gateway
from forge.pipeline.states import RunState


def _block_network() -> None:
    def refuse(*_a: Any, **_k: Any) -> NoReturn:
        raise OSError("network disabled for replay check")

    socket.socket.connect = refuse  # type: ignore[method-assign]
    socket.create_connection = refuse


async def _run_case(settings: Any, sf: Any, case: Any, target: Any) -> tuple[dict, dict]:
    gw = TargetedGateway(Gateway(sf, settings), target)

    def ctx(stage: RunState, previous: dict[str, Any] | None = None) -> AgentContext:
        return AgentContext(
            run_id=None,  # type: ignore[arg-type]  # no run row: nothing stored or charged
            stage=stage,
            project_title=case.name,
            idea_text=case.inputs[0].text,
            settings=settings,
            gateway=gw,
            inputs=case.inputs,
            previous=previous or {},
        )

    clarification = await IntakeAgent().run(ctx(RunState.CLARIFYING))
    answered = default_answers(clarification)
    brief = await MergeAgent().run(ctx(RunState.BRIEFING, {ClarificationSet.KIND: answered}))
    return clarification, brief


async def main() -> int:
    base = get_settings()
    target = local_target(os.environ.get("RECORD_BASE_URL", "http://localhost:11434/v1"))
    engine = create_engine(base)
    sf = create_session_factory(engine)
    cases = await build_cases()
    recorded: dict[str, tuple[dict, dict]] = {}
    try:
        record = base.model_copy(update={"llm_mode": LLMMode.RECORD})
        for case in cases:
            clarification, brief = await _run_case(record, sf, case, target)
            cs, ib = ClarificationSet.model_validate(clarification), IdeaBrief.model_validate(brief)
            recorded[case.name] = (clarification, brief)
            print(
                f"{case.name}: size {cs.size}, {len(cs.questions)} questions, "
                f"brief '{ib.title}', {len(ib.provenance)} provenance entries"
            )
            print("   Q-1:", cs.questions[0].text)
        _block_network()
        replay = base.model_copy(update={"llm_mode": LLMMode.REPLAY})
        for case in cases:
            if await _run_case(replay, sf, case, target) != recorded[case.name]:
                raise RuntimeError(f"{case.name}: replay differs from recording")
        print("replay offline: identical for", ", ".join(recorded))
        manifest = Path(record.llm_fixtures_dir) / MANIFEST
        manifest.write_text(json.dumps({"model": target.model, "cases": recorded}, indent=1))
        print("manifest:", manifest)
        return 0
    finally:
        await engine.dispose()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
