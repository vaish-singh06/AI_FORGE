"""Model providers behind the gateway (ADR-012)."""

from __future__ import annotations

from typing import Any

import httpx

from forge.core.config import Settings
from forge.gateway.providers.anthropic_adapter import AnthropicAdapter
from forge.gateway.providers.base import Adapter
from forge.gateway.providers.catalog import PRESETS
from forge.gateway.providers.openai_compat import OpenAICompatAdapter
from forge.retrieval.transport import PinnedTransport


def make_adapters(
    settings: Settings,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    anthropic_client_factory: Any = None,
) -> dict[str, Adapter]:
    """One adapter per API family; tests inject a mock transport / fake SDK client.

    Without an injected transport, OpenAI-compatible requests (every preset whose address a
    user can set) go through the pinned transport: public addresses only (or the exactly named
    local hosts in ``custom_provider_hosts``), connection pinned to the checked IP (ADR-014 D18,
    closes the M2 risk on T13). The Anthropic SDK talks only to its fixed vendor address.
    """
    pinned = PinnedTransport(settings.custom_provider_hosts)
    return {
        "anthropic": AnthropicAdapter(settings.llm_timeout_s, anthropic_client_factory),
        "openai_compatible": OpenAICompatAdapter(
            settings.llm_timeout_s, settings.llm_provider_timeout_s, transport or pinned
        ),
    }


def adapter_for(adapters: dict[str, Adapter], preset: str) -> Adapter:
    return adapters[PRESETS[preset].adapter]
