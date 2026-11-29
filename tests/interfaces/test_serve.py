"""`openit-serve` starts uvicorn on the app factory with JSON logs only (ruling R16)."""

import importlib
import os
from pathlib import Path
from typing import Any

import pytest
import uvicorn

from openit.interfaces import serve


def _run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, argv: list[str], **env: str
) -> tuple[tuple[Any, ...], dict[str, Any]]:
    _settings_env(monkeypatch, tmp_path, **env)
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    configured: list[bool] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(serve, "configure_logging", lambda: configured.append(True))
    serve.main(argv)
    assert configured == [True]
    assert len(calls) == 1
    return calls[0]


def test_serve_runs_the_factory_without_uvicorn_logging(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    args, kwargs = _run(monkeypatch, tmp_path, [])

    assert args == ("openit.interfaces.api.app:create_app_from_env",)
    assert kwargs == {
        "factory": True,
        "host": "127.0.0.1",
        "port": 8000,
        "log_config": None,
        "access_log": False,
        "proxy_headers": True,
        "forwarded_allow_ips": "127.0.0.1",
        "timeout_graceful_shutdown": 70,
    }
    module, _, name = args[0].partition(":")
    assert callable(getattr(importlib.import_module(module), name))


def test_serve_takes_host_and_port(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _, kwargs = _run(monkeypatch, tmp_path, ["--host", "0.0.0.0", "--port", "9001"])

    assert (kwargs["host"], kwargs["port"]) == ("0.0.0.0", 9001)


def test_serve_passes_proxy_settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _, kwargs = _run(monkeypatch, tmp_path, [], OPENIT_FORWARDED_ALLOW_IPS="10.0.0.2,10.0.0.3")

    assert kwargs["proxy_headers"] is True
    assert kwargs["forwarded_allow_ips"] == "10.0.0.2,10.0.0.3"


def _settings_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, **override: str) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    env = {
        "OPENIT_DATABASE_URL": "postgresql+asyncpg://u:SECRETPW@h/db",
        "OPENIT_QUESTIONNAIRE_DIR": str(tmp_path),
        "OPENIT_PROMPTS_DIR": str(tmp_path),
        "OPENIT_VLLM_A_URL": "http://a",
        "OPENIT_VLLM_B_URL": "http://b",
        "OPENIT_KEYCLOAK_PUBLIC_URL": "https://login.example.test",
        "OPENIT_KEYCLOAK_INTERNAL_URL": "http://keycloak:8080",
        "OPENIT_WEB_CLIENT_SECRET": "web-secret",
        "OPENIT_BACKEND_CLIENT_SECRET": "backend-secret",
        "OPENIT_PUBLIC_BASE_URL": "https://openit.example.test",
        "OPENIT_SESSION_SECRET": "session-secret",
        "OPENIT_ADDRESS_LIMITS": "on",
        **override,
    }
    for name in [n for n in os.environ if n.startswith("OPENIT_")]:
        monkeypatch.delenv(name)
    for name, value in env.items():
        monkeypatch.setenv(name, value)


def _refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> tuple[int | None, str]:
    calls: list[object] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: calls.append(a))
    monkeypatch.setattr(serve, "configure_logging", lambda: None)
    code = serve.main([])
    assert calls == []
    captured = capsys.readouterr()
    return code, captured.out + captured.err


def test_serve_with_bad_settings_prints_names_only(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _settings_env(monkeypatch, tmp_path)
    monkeypatch.delenv("OPENIT_VLLM_B_URL")

    code, output = _refused(monkeypatch, capsys)

    assert code == 2
    assert "OPENIT_VLLM_B_URL: missing" in output
    assert "SECRETPW" not in output
    assert "Traceback" not in output


def test_serve_with_an_invalid_value_does_not_print_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _settings_env(monkeypatch, tmp_path, OPENIT_TURN_CONCURRENCY="abc")

    code, output = _refused(monkeypatch, capsys)

    assert code == 2
    assert "OPENIT_TURN_CONCURRENCY: invalid" in output
    assert "abc" not in output
    assert "SECRETPW" not in output
    assert "Traceback" not in output


def test_serve_drains_for_the_shutdown_grace(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _, kwargs = _run(monkeypatch, tmp_path, [])
    assert kwargs["timeout_graceful_shutdown"] == 70

    _, kwargs = _run(monkeypatch, tmp_path, [], OPENIT_SHUTDOWN_GRACE_SECONDS="95")
    assert kwargs["timeout_graceful_shutdown"] == 95
