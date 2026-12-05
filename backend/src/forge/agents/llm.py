"""Structured model calls with code-checked rules and exactly one repair attempt (M2, D8)."""

from __future__ import annotations

import json
from collections.abc import Callable, Sequence
from typing import Any

from pydantic import BaseModel

from forge.agents.base import AgentContext, AgentOutputError, InputDoc
from forge.gateway.errors import LLMSchemaError
from forge.gateway.providers.base import Document
from forge.intake.validate import leak_errors

Check = Callable[[Any], list[str]]

_KIND_LABEL = {"text": "Idea description", "file": "Uploaded file", "link": "Web page"}


def input_documents(inputs: Sequence[InputDoc]) -> list[Document]:
    """The user's material as untrusted documents (never in the system prompt; D7)."""
    return [Document(title=f"{_KIND_LABEL[d.kind]}: {d.name}"[:200], text=d.text) for d in inputs]


def json_document(title: str, data: Any) -> Document:
    return Document(title=title, text=json.dumps(data, ensure_ascii=False, indent=1))


def _repair_message(errors: Sequence[str]) -> str:
    listed = "\n".join(f"- {e}" for e in errors[:12])
    return (
        "Your previous answer broke these rules:\n"
        f"{listed}\n"
        "Return the corrected JSON object only, following every rule."
    )


async def structured_call[M: BaseModel](
    ctx: AgentContext,
    agent: str,
    schema: type[M],
    instruction: str,
    documents: Sequence[Document],
    check: Check,
) -> M:
    """Call the model; if the output is invalid or breaks a rule, ask once for a repair.

    ``instruction`` is FORGE's own text (never user input). Raises AgentOutputError with the
    remaining problems if the repaired answer still fails.
    """
    if ctx.gateway is None:  # pragma: no cover - the registry only builds real agents with one
        raise AgentOutputError(f"{agent}: no model gateway configured")
    messages: list[dict[str, Any]] = [{"role": "user", "content": instruction}]
    errors: list[str] = []
    for attempt in range(2):
        try:
            result = await ctx.gateway.call(
                agent,
                messages,
                run_id=ctx.run_id,
                documents=list(documents),
                output_schema=schema,
            )
        except LLMSchemaError as exc:
            text, errors = exc.text, list(exc.details) or [str(exc)]
        else:
            text = result.text
            parsed = result.parsed
            if not isinstance(parsed, schema):  # pragma: no cover - the gateway parsed it
                raise AgentOutputError(f"{agent}: the gateway returned no parsed output")
            errors = leak_errors(text) + check(parsed)
            if not errors:
                return parsed
        if attempt == 0:
            messages = [
                *messages,
                {"role": "assistant", "content": text or "(no output)"},
                {"role": "user", "content": _repair_message(errors)},
            ]
    raise AgentOutputError(
        f"{agent}: the model's answer still broke the rules after one repair: "
        + "; ".join(errors[:5])
    )
