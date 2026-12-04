"""Agent prompts: ``prompts/<agent>.md`` with YAML front matter.

Front matter keys: version, model, max_tokens, effort, description.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from forge.gateway.pricing import ALLOWED_MODELS

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n(.*)\Z", re.DOTALL)
_AGENT_NAME = re.compile(r"^[a-z][a-z0-9_]{1,59}$")


class PromptMeta(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    model: str
    max_tokens: int = Field(ge=1, le=128_000)
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    description: str = ""


@dataclass(frozen=True)
class Prompt:
    agent: str
    meta: PromptMeta
    system: str


class PromptError(ValueError):
    pass


@lru_cache(maxsize=128)
def load_prompt(prompts_dir: Path, agent: str) -> Prompt:
    if not _AGENT_NAME.fullmatch(agent):  # also blocks path traversal
        raise PromptError(f"invalid agent name {agent!r}")
    path = prompts_dir / f"{agent}.md"
    if not path.is_file():
        raise PromptError(f"no prompt file for agent {agent!r}")
    match = _FRONT_MATTER.match(path.read_text(encoding="utf-8"))
    if match is None:
        raise PromptError(f"{path.name}: missing '---' front matter")
    meta = PromptMeta.model_validate(yaml.safe_load(match.group(1)) or {})
    if meta.model not in ALLOWED_MODELS:
        raise PromptError(f"{path.name}: model {meta.model!r} is not allowed")
    system = match.group(2).strip()
    if not system:
        raise PromptError(f"{path.name}: empty prompt body")
    return Prompt(agent=agent, meta=meta, system=system)
