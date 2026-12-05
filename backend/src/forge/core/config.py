"""Application settings, read from environment variables (and a local .env file).

The app refuses to start when a required value is missing or invalid, with an error
that names the variable. Secrets are `SecretStr`, so they never appear in repr() or logs.
"""

from enum import StrEnum
from functools import lru_cache
from pathlib import Path
from typing import Annotated

from pydantic import Field, PostgresDsn, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class AppEnv(StrEnum):
    LOCAL = "local"
    TEST = "test"
    STAGING = "staging"
    PRODUCTION = "production"


class LLMMode(StrEnum):
    STUB = "stub"
    REPLAY = "replay"
    RECORD = "record"
    LIVE = "live"


BACKEND_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = AppEnv.LOCAL
    app_version: str = "0.0.1"
    git_sha: str = "unknown"
    log_level: str = Field(default="INFO", pattern=r"^(DEBUG|INFO|WARNING|ERROR)$")

    # Required: the app's (least-privilege) database connection.
    database_url: SecretStr
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_statement_timeout_ms: int = Field(default=15_000, ge=100)
    db_lock_timeout_ms: int = Field(default=5_000, ge=100)

    cors_allowed_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    trusted_hosts: Annotated[list[str], NoDecode] = ["localhost", "127.0.0.1", "backend"]
    max_request_body_bytes: int = Field(default=1_048_576, ge=1024)

    # Sessions and login throttling (ADR-010).
    session_idle_hours: int = Field(default=12, ge=1, le=72)
    session_absolute_days: int = Field(default=7, ge=1, le=30)
    login_max_failures: int = Field(default=5, ge=3, le=20)
    login_window_minutes: int = Field(default=15, ge=1, le=1440)
    login_max_lockout_seconds: int = Field(default=900, ge=30)

    # Worker (ADR-011). Backoff seconds are per retry: 1st, 2nd, ... (last value repeats).
    worker_poll_interval_s: float = Field(default=1.0, gt=0, le=30)
    #: Touched every 10 s by a live worker; the container healthcheck reads its age.
    worker_heartbeat_file: str = "/tmp/forge-worker.alive"  # noqa: S108  # nosec B108 - liveness marker, private tmpfs
    worker_heartbeat_s: float = Field(default=30.0, gt=0)
    worker_stale_after_s: int = Field(default=600, ge=10)
    worker_cancel_check_s: float = Field(default=1.0, gt=0, le=10)
    retry_backoff_s: Annotated[list[float], NoDecode] = [2.0, 8.0, 30.0]
    job_max_attempts: int = Field(default=3, ge=1, le=10)

    # Stub agents (M1): artificial delay and forced failures for manual tests TC-M1.2 / TC-M1.8.
    stub_stage_delay_s: float = Field(default=0.0, ge=0, le=600)
    stub_fail_stages: Annotated[list[str], NoDecode] = []

    # API limits.
    runs_per_user_per_hour: int = Field(default=10, ge=1, le=1000)
    sse_max_duration_s: int = Field(default=1800, ge=10)
    sse_poll_interval_s: float = Field(default=0.5, gt=0, le=5)

    # LLM gateway (ADR-012). stub: no model calls; replay: recorded fixtures only, no network;
    # record: live call + save fixture; live: real calls. CI uses stub/replay only.
    llm_mode: LLMMode = LLMMode.STUB
    llm_timeout_s: float = Field(default=600.0, gt=0)
    llm_max_attempts: int = Field(default=3, ge=1, le=6)
    prompts_dir: Path = BACKEND_DIR / "prompts"
    llm_fixtures_dir: Path = BACKEND_DIR / "fixtures" / "llm"

    llm_provider_timeout_s: float = Field(default=20.0, gt=0, le=120)  # key validation, model lists

    # Bring-your-own-key (ADR-012). 32 random bytes, base64. Needed to save provider keys.
    credential_encryption_key: SecretStr | None = None
    #: Hosts a user-supplied base URL may use over plain http (local model servers). Anything
    #: else must be https and resolve to a public address.
    custom_provider_hosts: Annotated[list[str], NoDecode] = [
        "localhost",
        "127.0.0.1",
        "host.docker.internal",
        "ollama",
    ]
    run_cost_cap_usd: float = Field(default=15.0, gt=0)

    # Link fetching for idea inputs (M2, ADR-013 §4). Hosts listed here skip the public-address
    # rule: only for local mock servers in dev/test. Empty in production.
    fetch_allowed_hosts: Annotated[list[str], NoDecode] = []
    fetch_timeout_s: float = Field(default=10.0, gt=0, le=30)

    # Retrieval (M3, ADR-014). The mock search provider is offered only outside staging and
    # production, and only when this address is set (the e2e mock server).
    search_mock_url: str | None = None
    search_timeout_s: float = Field(default=10.0, gt=0, le=30)
    #: Pages a new run may fetch from the web (cache hits do not count).
    fetch_budget_default: int = Field(default=150, ge=0, le=1000)
    #: Source tiers (P4). Read-only config, validated at start-up; no API changes it.
    source_tiers_file: Path = BACKEND_DIR / "config" / "source_tiers.yaml"

    @field_validator(
        "cors_allowed_origins",
        "trusted_hosts",
        "stub_fail_stages",
        "retry_backoff_s",
        "custom_provider_hosts",
        "fetch_allowed_hosts",
        mode="before",
    )
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [item.strip() for item in value.split(",") if item.strip()]
        return value

    @field_validator("cors_allowed_origins")
    @classmethod
    def _no_wildcard_origin(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("wildcard '*' is not allowed; list explicit origins")
        return value

    @field_validator("database_url")
    @classmethod
    def _valid_postgres_url(cls, value: SecretStr) -> SecretStr:
        PostgresDsn(value.get_secret_value())  # raises if malformed
        return value

    @property
    def is_production_like(self) -> bool:
        return self.app_env in {AppEnv.STAGING, AppEnv.PRODUCTION}

    @property
    def cookie_secure(self) -> bool:
        """Cookies need HTTPS everywhere except plain-http local development and tests."""
        return self.app_env not in {AppEnv.LOCAL, AppEnv.TEST}

    @property
    def docs_enabled(self) -> bool:
        return self.app_env in {AppEnv.LOCAL, AppEnv.TEST}


@lru_cache
def get_settings() -> Settings:
    return Settings()  # values come from the environment
