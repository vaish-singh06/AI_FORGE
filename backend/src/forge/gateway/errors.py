"""Errors raised by the LLM gateway. The worker maps them to run states."""

from __future__ import annotations


class GatewayError(RuntimeError):
    """Base class. Retryable unless stated otherwise."""


class BudgetExceededError(GatewayError):
    """The next call would push the run over its cost cap. The run is paused, not retried."""


class LLMRefusedError(GatewayError):
    """The model refused (stop_reason == "refusal")."""


class LLMTruncatedError(GatewayError):
    """Output hit max_tokens before finishing."""


class LLMSchemaError(GatewayError):
    """Output did not match the requested schema.

    ``text`` is the model's raw output and ``details`` a few short validation messages, so a
    caller can ask the model to repair its answer (M2 agents).
    """

    def __init__(self, message: str, *, text: str = "", details: tuple[str, ...] = ()) -> None:
        super().__init__(message)
        self.text = text
        self.details = details


class ReplayMissingError(GatewayError):
    """Replay mode found no recorded fixture for this request. Not retryable."""
