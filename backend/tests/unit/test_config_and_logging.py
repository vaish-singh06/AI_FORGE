"""Settings validation and log redaction."""

import json
from collections.abc import Callable

import pytest
from pydantic import ValidationError

from forge.core.config import Settings
from forge.core.logging import REDACTED, configure_logging, get_logger, redact_processor
from forge.db.session import to_async_url


# AC-P2.2
def test_missing_database_url_names_the_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)  # type: ignore[call-arg]
    assert "database_url" in str(exc.value)


def test_malformed_database_url_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="not-a-url")  # type: ignore[call-arg, arg-type]


def test_wildcard_cors_rejected(make_settings: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError):
        make_settings(cors_allowed_origins="*")


def test_csv_lists_parsed(make_settings: Callable[..., Settings]) -> None:
    s = make_settings(cors_allowed_origins="http://a.test, http://b.test")
    assert s.cors_allowed_origins == ["http://a.test", "http://b.test"]


def test_secrets_hidden_in_repr(make_settings: Callable[..., Settings]) -> None:
    s = make_settings(credential_encryption_key="sk-ant-realLookingKey123456")
    assert "realLookingKey" not in repr(s)
    assert "test@127.0.0.1" not in repr(s)


def test_to_async_url() -> None:
    assert to_async_url("postgresql://u:p@h/d") == "postgresql+asyncpg://u:p@h/d"
    assert to_async_url("postgres://u:p@h/d") == "postgresql+asyncpg://u:p@h/d"
    assert to_async_url("postgresql+asyncpg://u:p@h/d") == "postgresql+asyncpg://u:p@h/d"


def test_redaction_by_key() -> None:  # AC-P2.5
    event = redact_processor(
        None,
        "info",
        {
            "event": "x",
            "api_key": "abc",
            "Authorization": "Bearer abc",
            "nested": {"password": "p", "ok": "fine"},
        },
    )
    assert event["api_key"] == REDACTED
    assert event["Authorization"] == REDACTED
    assert event["nested"] == {"password": REDACTED, "ok": "fine"}


def test_redaction_by_value_pattern() -> None:
    event = redact_processor(
        None,
        "info",
        {
            "event": "calling with sk-ant-abcdefgh12345678",
            "url": "postgresql://forge_app:hunter2@db/forge",
            "items": ["ghp_abcdefghijklmnopqrstuvwx"],
        },
    )
    assert "sk-ant-abcdefgh" not in event["event"]
    assert "hunter2" not in event["url"]
    assert "ghp_" not in event["items"][0]


def test_rendered_log_line_is_redacted(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO", json_logs=True)
    get_logger("t").info("calling", api_key="sk-ant-shouldnotappear", user="alice")
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line["api_key"] == REDACTED
    assert line["user"] == "alice"
