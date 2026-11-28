"""`openit-serve` starts uvicorn on the app factory with JSON logs only (ruling R16)."""

import importlib
from typing import Any

import pytest
import uvicorn

from openit.interfaces import serve


def _run(
    monkeypatch: pytest.MonkeyPatch, argv: list[str]
) -> tuple[tuple[Any, ...], dict[str, Any]]:
    calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
    configured: list[bool] = []
    monkeypatch.setattr(uvicorn, "run", lambda *a, **kw: calls.append((a, kw)))
    monkeypatch.setattr(serve, "configure_logging", lambda: configured.append(True))
    serve.main(argv)
    assert configured == [True]
    assert len(calls) == 1
    return calls[0]


def test_serve_runs_the_factory_without_uvicorn_logging(monkeypatch: pytest.MonkeyPatch) -> None:
    args, kwargs = _run(monkeypatch, [])

    assert args == ("openit.interfaces.api.app:create_app_from_env",)
    assert kwargs == {
        "factory": True,
        "host": "127.0.0.1",
        "port": 8000,
        "log_config": None,
        "access_log": False,
    }
    module, _, name = args[0].partition(":")
    assert callable(getattr(importlib.import_module(module), name))


def test_serve_takes_host_and_port(monkeypatch: pytest.MonkeyPatch) -> None:
    _, kwargs = _run(monkeypatch, ["--host", "0.0.0.0", "--port", "9001"])

    assert (kwargs["host"], kwargs["port"]) == ("0.0.0.0", 9001)
