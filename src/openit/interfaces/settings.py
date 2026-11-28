"""Settings from `OPENIT_*` environment variables and `.env`, built only at the wiring point."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class DatabaseSettings(BaseSettings):
    """What the operator commands need: the database and the model-error retention, which
    the app and `openit-admin errors purge` must agree on (ruling R20)."""

    model_config = SettingsConfigDict(env_prefix="OPENIT_", env_file=".env", extra="ignore")

    database_url: str
    model_error_retention_days: int = 180


class AppSettings(DatabaseSettings):
    """Everything the web service needs. Missing required values stop the start."""

    questionnaire_dir: Path
    prompts_dir: Path
    vllm_a_url: str
    vllm_b_url: str
    vllm_a_model: str = "openit-a"
    vllm_b_model: str = "openit-b"
    a_max_model_len: int = 5120
    b_max_model_len: int = 4096
    after_first_token_seconds: float = 30.0
    first_token_budget_seconds: float = 20.0
    turn_concurrency: int = 1
    stale_lock_seconds: float = 300.0
