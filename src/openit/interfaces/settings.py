"""Settings from `OPENIT_*` environment variables and `.env`, built only at the wiring point."""

from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, ValidationError, ValidationInfo, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """What the operator commands need: the database and the model-error retention, which
    the app and `openit-admin errors purge` must agree on (ruling R20)."""

    model_config = SettingsConfigDict(
        env_prefix="OPENIT_", env_file=".env", extra="ignore", hide_input_in_errors=True
    )

    database_url: SecretStr = Field(min_length=1)
    model_error_retention_days: int = Field(default=180, ge=1)


class KeycloakSettings(DatabaseSettings):
    """What `openit-admin keys` needs on top of the database: the server's own way into
    Keycloak. Secrets are SecretStr, so a repr or a validation error never shows them."""

    keycloak_internal_url: str
    keycloak_realm: str = "openit"
    web_client_id: str = "openit-web"
    web_client_secret: SecretStr = Field(min_length=1)
    backend_client_id: str = "openit-backend"
    backend_client_secret: SecretStr = Field(min_length=1)


class AppSettings(KeycloakSettings):
    """Everything the web service needs. Missing required values stop the start."""

    questionnaire_dir: Path
    prompts_dir: Path
    vllm_a_url: str
    vllm_b_url: str
    vllm_a_model: str = "openit-a"
    vllm_b_model: str = "openit-b"
    # The model servers' bearer key (vLLM --api-key); unset, the clients send "EMPTY".
    vllm_api_key: SecretStr | None = None
    a_max_model_len: int = 5120
    b_max_model_len: int = 4096
    after_first_token_seconds: float = Field(default=30.0, gt=0, allow_inf_nan=False)
    first_token_budget_seconds: float = Field(default=20.0, gt=0, allow_inf_nan=False)
    turn_concurrency: int = Field(default=1, ge=1)
    stale_lock_seconds: float = Field(default=300.0, allow_inf_nan=False)  # see the validator below
    # Accounts and security (phase 5 design §15.5). Secrets are SecretStr, so a repr or a
    # validation error never shows them.
    # The browser's Keycloak address, which `iss` is based on.
    keycloak_public_url: str
    # The app's own public address; the login redirect URI is this plus /auth/callback.
    public_base_url: str
    session_secret: SecretStr = Field(min_length=1)
    # Limits by client address: "off" where every client shows one address (Docker Desktop),
    # since one attacker would then block everyone (ADR 0014). No default: the installer
    # chooses.
    address_limits: Literal["on", "off"]
    session_idle_minutes: int = Field(default=30, ge=6)
    session_max_hours: int = Field(default=12, ge=1)
    expose_api_docs: bool = False
    # An API key is issued only in a web session that logged in this recently (ASVS 7.5.1).
    api_key_issue_max_session_minutes: int = Field(default=10, ge=1)
    forwarded_allow_ips: str = "127.0.0.1"
    # How long uvicorn lets running turns finish after SIGTERM; keep it above the turn budgets.
    shutdown_grace_seconds: int = Field(default=70, ge=1)
    # Must be the role in openit-web's `scopeMappings` (realm file), the only one a web
    # token can carry: another value refuses every web session.
    patient_role: str = "patient"
    # The built web app (`web/dist`); unset, the app serves the API only.
    web_dir: Path | None = None

    @field_validator("vllm_api_key", mode="before")
    @classmethod
    def _model_key_clean(cls, value: object) -> object:
        """An empty key (a blank `.env` or compose line) is no key. A key with whitespace
        fails every call, and the client's error text would hold it, so it is refused here
        without echoing it."""
        if value == "":
            return None
        if isinstance(value, str) and any(char.isspace() for char in value):
            raise ValueError("the model key must not contain whitespace")
        return value

    @field_validator("stale_lock_seconds")
    @classmethod
    def _outlasts_the_model_budgets(cls, value: float, info: ValidationInfo) -> float:
        """A turn's lock must not be taken as stale while its model calls may still run.
        A field validator, so `problem_lines` names this setting."""
        first = info.data.get("first_token_budget_seconds")
        after = info.data.get("after_first_token_seconds")
        if first is not None and after is not None and value <= first + after:
            raise ValueError("stale_lock_seconds must exceed both model budgets together")
        return value


def problem_lines(error: ValidationError) -> list[str]:
    """One `OPENIT_<NAME>: missing|invalid` line per bad setting. Never the value, the
    message, or the traceback: pydantic puts input values (a database password) there."""
    lines: list[str] = []
    for problem in error.errors():
        if not problem["loc"]:
            continue
        name = f"OPENIT_{str(problem['loc'][0]).upper()}"
        lines.append(f"{name}: {'missing' if problem['type'] == 'missing' else 'invalid'}")
    return lines
