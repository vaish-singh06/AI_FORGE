import pytest
from pydantic import Field, ValidationError

from forge.api.schemas import RequestModel


class _Example(RequestModel):
    name: str = Field(max_length=10)


def test_request_model_rejects_unknown_fields() -> None:
    with pytest.raises(ValidationError, match="extra"):
        _Example.model_validate({"name": "a", "is_admin": True})


def test_request_model_enforces_limits_and_strips() -> None:
    assert _Example.model_validate({"name": "  ok  "}).name == "ok"
    with pytest.raises(ValidationError):
        _Example.model_validate({"name": "x" * 11})
