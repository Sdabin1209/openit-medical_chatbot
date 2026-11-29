from pathlib import Path

import pytest
from pydantic import SecretStr, ValidationError

from openit.interfaces.settings import (
    AppSettings,
    DatabaseSettings,
    KeycloakSettings,
    problem_lines,
)

REQUIRED = {
    "OPENIT_DATABASE_URL": "postgresql+asyncpg://u:p@h/db",
    "OPENIT_QUESTIONNAIRE_DIR": "q",
    "OPENIT_PROMPTS_DIR": "p",
    "OPENIT_VLLM_A_URL": "http://a/v1",
    "OPENIT_VLLM_B_URL": "http://b/v1",
    "OPENIT_KEYCLOAK_PUBLIC_URL": "https://login.example.test",
    "OPENIT_KEYCLOAK_INTERNAL_URL": "http://keycloak:8080",
    "OPENIT_WEB_CLIENT_SECRET": "web-secret-value",
    "OPENIT_BACKEND_CLIENT_SECRET": "backend-secret-value",
    "OPENIT_PUBLIC_BASE_URL": "https://openit.example.test",
    "OPENIT_SESSION_SECRET": "session-secret-value",
    "OPENIT_ADDRESS_LIMITS": "on",
}


def test_settings_env_prefix_and_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    settings = AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://u:p@h/db"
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
    assert settings.keycloak_public_url == "https://login.example.test"
    assert settings.keycloak_internal_url == "http://keycloak:8080"
    assert settings.keycloak_realm == "openit"
    assert settings.web_client_id == "openit-web"
    assert settings.backend_client_id == "openit-backend"
    assert settings.public_base_url == "https://openit.example.test"
    assert settings.session_idle_minutes == 30
    assert settings.session_max_hours == 12
    assert settings.expose_api_docs is False
    assert settings.forwarded_allow_ips == "127.0.0.1"
    assert settings.patient_role == "patient"


def test_settings_secrets_stay_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    settings = AppSettings(_env_file=None)  # type: ignore[call-arg]
    secrets = {
        "web-secret-value": settings.web_client_secret,
        "backend-secret-value": settings.backend_client_secret,
        "session-secret-value": settings.session_secret,
    }
    for value, secret in secrets.items():
        assert isinstance(secret, SecretStr)
        assert secret.get_secret_value() == value
        assert value not in repr(settings)
        assert value not in str(settings)


@pytest.mark.parametrize(
    "name",
    [
        "OPENIT_KEYCLOAK_PUBLIC_URL",
        "OPENIT_KEYCLOAK_INTERNAL_URL",
        "OPENIT_WEB_CLIENT_SECRET",
        "OPENIT_BACKEND_CLIENT_SECRET",
        "OPENIT_PUBLIC_BASE_URL",
        "OPENIT_SESSION_SECRET",
    ],
)
def test_keycloak_and_session_values_are_required(
    monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv(name)
    with pytest.raises(ValidationError) as info:
        AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert name.removeprefix("OPENIT_").lower() in str(info.value)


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
    assert settings.database_url.get_secret_value() == "postgresql+asyncpg://u:p@h/db"


def test_database_settings_carry_the_model_error_retention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The app and openit-admin read the retention from one place (ruling R20).
    monkeypatch.setenv("OPENIT_DATABASE_URL", "postgresql+asyncpg://u:p@h/db")
    monkeypatch.delenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", raising=False)
    assert DatabaseSettings(_env_file=None).model_error_retention_days == 180  # type: ignore[call-arg]
    monkeypatch.setenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", "400")
    assert DatabaseSettings(_env_file=None).model_error_retention_days == 400  # type: ignore[call-arg]


@pytest.mark.parametrize(
    "name",
    ["OPENIT_WEB_CLIENT_SECRET", "OPENIT_BACKEND_CLIENT_SECRET", "OPENIT_SESSION_SECRET"],
)
def test_empty_secret_is_invalid(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv(name, "")
    with pytest.raises(ValidationError) as info:
        AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert problem_lines(info.value) == [f"{name}: invalid"]


def test_address_limits_has_no_default(monkeypatch: pytest.MonkeyPatch) -> None:
    for key, value in REQUIRED.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("OPENIT_ADDRESS_LIMITS")
    with pytest.raises(ValidationError) as info:
        AppSettings(_env_file=None)  # type: ignore[call-arg]
    assert problem_lines(info.value) == ["OPENIT_ADDRESS_LIMITS: missing"]


@pytest.mark.parametrize("value", ["", "ON", "true", "1", "yes"])
def test_address_limits_takes_only_on_or_off(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    for key, text in REQUIRED.items():
        monkeypatch.setenv(key, text)
    monkeypatch.setenv("OPENIT_ADDRESS_LIMITS", value)
    with pytest.raises(ValidationError) as info:
        AppSettings(_env_file=None)  # type: ignore[call-arg]
    lines = problem_lines(info.value)
    assert lines == ["OPENIT_ADDRESS_LIMITS: invalid"]


@pytest.mark.parametrize("value", ["on", "off"])
def test_address_limits_loads_on_and_off(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    for key, text in REQUIRED.items():
        monkeypatch.setenv(key, text)
    monkeypatch.setenv("OPENIT_ADDRESS_LIMITS", value)
    assert AppSettings(_env_file=None).address_limits == value  # type: ignore[call-arg]


def _load(monkeypatch: pytest.MonkeyPatch, **override: str) -> AppSettings:
    for key, value in {**REQUIRED, **override}.items():
        monkeypatch.setenv(key, value)
    return AppSettings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ("name", "bad", "good"),
    [
        ("OPENIT_TURN_CONCURRENCY", "0", "1"),
        ("OPENIT_FIRST_TOKEN_BUDGET_SECONDS", "0", "0.5"),
        ("OPENIT_AFTER_FIRST_TOKEN_SECONDS", "-1", "0.5"),
        ("OPENIT_SESSION_IDLE_MINUTES", "5", "6"),
        ("OPENIT_SESSION_MAX_HOURS", "0", "1"),
        ("OPENIT_MODEL_ERROR_RETENTION_DAYS", "0", "1"),
        ("OPENIT_API_KEY_ISSUE_MAX_SESSION_MINUTES", "0", "1"),
        ("OPENIT_SHUTDOWN_GRACE_SECONDS", "0", "1"),
        ("OPENIT_STALE_LOCK_SECONDS", "50", "51"),
    ],
)
def test_setting_bounds_are_refused_with_the_setting_name(
    monkeypatch: pytest.MonkeyPatch, name: str, bad: str, good: str
) -> None:
    with pytest.raises(ValidationError) as info:
        _load(monkeypatch, **{name: bad})
    assert problem_lines(info.value) == [f"{name}: invalid"]
    _load(monkeypatch, **{name: good})


def test_stale_lock_must_outlast_both_model_budgets(monkeypatch: pytest.MonkeyPatch) -> None:
    for value in ("50", "30"):
        with pytest.raises(ValidationError) as info:
            _load(monkeypatch, OPENIT_STALE_LOCK_SECONDS=value)
        assert problem_lines(info.value) == ["OPENIT_STALE_LOCK_SECONDS: invalid"]
    with pytest.raises(ValidationError) as info:
        _load(
            monkeypatch,
            OPENIT_STALE_LOCK_SECONDS="300",
            OPENIT_AFTER_FIRST_TOKEN_SECONDS="300",
        )
    assert problem_lines(info.value) == ["OPENIT_STALE_LOCK_SECONDS: invalid"]


def test_shutdown_grace_and_model_key_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = _load(monkeypatch)
    assert settings.shutdown_grace_seconds == 70
    assert settings.vllm_api_key is None


def test_database_password_and_model_key_stay_hidden(monkeypatch: pytest.MonkeyPatch) -> None:
    url = "postgresql+asyncpg://u:DB-PASSWORD-VALUE@h/db"
    settings = _load(monkeypatch, OPENIT_DATABASE_URL=url, OPENIT_VLLM_API_KEY="model-key-value")
    assert settings.database_url.get_secret_value() == url
    assert settings.vllm_api_key is not None
    assert settings.vllm_api_key.get_secret_value() == "model-key-value"
    for text in (repr(settings), str(settings)):
        assert "DB-PASSWORD-VALUE" not in text
        assert "model-key-value" not in text
    with pytest.raises(ValidationError) as info:
        _load(monkeypatch, OPENIT_TURN_CONCURRENCY="0")
    assert "DB-PASSWORD-VALUE" not in str(info.value)
    assert "model-key-value" not in str(info.value)


def test_database_settings_hide_the_password_and_bound_the_retention(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENIT_DATABASE_URL", "postgresql+asyncpg://u:DB-PASSWORD-VALUE@h/db")
    assert "DB-PASSWORD-VALUE" not in repr(DatabaseSettings(_env_file=None))  # type: ignore[call-arg]
    monkeypatch.setenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", "0")
    with pytest.raises(ValidationError) as info:
        DatabaseSettings(_env_file=None)  # type: ignore[call-arg]
    assert problem_lines(info.value) == ["OPENIT_MODEL_ERROR_RETENTION_DAYS: invalid"]


SECRET_VALUES = {
    "OPENIT_DATABASE_URL": "postgresql+asyncpg://u:DB-PASSWORD-VALUE@h/db",
    "OPENIT_WEB_CLIENT_SECRET": "web-secret-value",
    "OPENIT_BACKEND_CLIENT_SECRET": "backend-secret-value",
    "OPENIT_SESSION_SECRET": "session-secret-value",
    "OPENIT_VLLM_API_KEY": "model-key-value",
}


def test_a_missing_setting_does_not_print_the_secrets_beside_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    for key, value in {**REQUIRED, **SECRET_VALUES}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("OPENIT_VLLM_B_URL")
    with pytest.raises(ValidationError) as info:
        AppSettings(_env_file=None)  # type: ignore[call-arg]
    for text in (str(info.value), repr(info.value)):
        for value in SECRET_VALUES.values():
            assert value not in text
    monkeypatch.setenv("OPENIT_VLLM_B_URL", "http://b/v1")
    monkeypatch.delenv("OPENIT_KEYCLOAK_INTERNAL_URL")
    with pytest.raises(ValidationError) as info:
        KeycloakSettings(_env_file=None)  # type: ignore[call-arg]
    for value in SECRET_VALUES.values():
        assert value not in str(info.value)


def test_an_empty_model_key_counts_as_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _load(monkeypatch, OPENIT_VLLM_API_KEY="").vllm_api_key is None


@pytest.mark.parametrize("key", [" zq9", "zq9 ", "zq9\n", "zq 9", "\tzq9"])
def test_a_model_key_with_whitespace_is_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    with pytest.raises(ValidationError) as info:
        _load(monkeypatch, OPENIT_VLLM_API_KEY=key)
    assert problem_lines(info.value) == ["OPENIT_VLLM_API_KEY: invalid"]
    assert "zq" not in str(info.value)


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
@pytest.mark.parametrize(
    "name",
    [
        "OPENIT_STALE_LOCK_SECONDS",
        "OPENIT_FIRST_TOKEN_BUDGET_SECONDS",
        "OPENIT_AFTER_FIRST_TOKEN_SECONDS",
    ],
)
def test_nan_and_infinity_are_refused_by_name(
    monkeypatch: pytest.MonkeyPatch, name: str, value: str
) -> None:
    with pytest.raises(ValidationError) as info:
        _load(monkeypatch, **{name: value})
    assert problem_lines(info.value) == [f"{name}: invalid"]
