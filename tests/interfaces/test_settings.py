from pathlib import Path

import pytest
from pydantic import ValidationError

from openit.interfaces.settings import AppSettings, DatabaseSettings

REQUIRED = {
    "OPENIT_DATABASE_URL": "postgresql+asyncpg://u:p@h/db",
    "OPENIT_QUESTIONNAIRE_DIR": "q",
    "OPENIT_PROMPTS_DIR": "p",
    "OPENIT_VLLM_A_URL": "http://a/v1",
    "OPENIT_VLLM_B_URL": "http://b/v1",
}


def test_settings_env_prefix_and_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    settings = AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == "postgresql+asyncpg://u:p@h/db"
    assert settings.questionnaire_dir == Path("q")
    assert settings.prompts_dir == Path("p")
    assert settings.vllm_a_url == "http://a/v1"
    assert settings.vllm_b_url == "http://b/v1"
    assert settings.vllm_a_model == "openit-a"
    assert settings.vllm_b_model == "openit-b"
    assert settings.a_max_model_len == 5120
    assert settings.b_max_model_len == 4096
    assert settings.after_first_token_seconds == 30.0
    assert settings.first_token_budget_seconds == 20.0
    assert settings.turn_concurrency == 1
    assert settings.model_error_retention_days == 180
    assert settings.stale_lock_seconds == 300.0


def test_app_settings_missing_required_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED.items():
        if key != "OPENIT_VLLM_B_URL":
            monkeypatch.setenv(key, value)
    monkeypatch.delenv("OPENIT_VLLM_B_URL", raising=False)
    with pytest.raises(ValidationError) as info:
        AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert "vllm_b_url" in str(info.value)


def test_database_settings_needs_only_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENIT_DATABASE_URL", "postgresql+asyncpg://u:p@h/db")
    monkeypatch.setenv("OPENIT_UNRELATED_KEY", "ignored")
    settings = DatabaseSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == "postgresql+asyncpg://u:p@h/db"


def test_database_settings_carry_the_model_error_retention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The app and openit-admin read the retention from one place (ruling R20).
    monkeypatch.setenv("OPENIT_DATABASE_URL", "postgresql+asyncpg://u:p@h/db")
    monkeypatch.delenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", raising=False)
    assert DatabaseSettings(_env_file=None).model_error_retention_days == 180  # type: ignore[call-arg]
    monkeypatch.setenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", "400")
    assert DatabaseSettings(_env_file=None).model_error_retention_days == 400  # type: ignore[call-arg]
