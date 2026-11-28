"""`openit-admin` refuses to run on missing or invalid settings, naming them (exit 2)."""

from pathlib import Path

import pytest

from openit.interfaces.admin import EXIT_USAGE, main


def test_missing_database_url_is_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)  # no .env here
    monkeypatch.delenv("OPENIT_DATABASE_URL", raising=False)
    assert main(["errors", "purge"]) == EXIT_USAGE
    assert "OPENIT_DATABASE_URL" in capsys.readouterr().err


def test_invalid_retention_is_named(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("OPENIT_DATABASE_URL", "postgresql+asyncpg://u:SECRET-PW@127.0.0.1:1/db")
    monkeypatch.setenv("OPENIT_MODEL_ERROR_RETENTION_DAYS", "half a year")
    assert main(["errors", "purge"]) == EXIT_USAGE
    err = capsys.readouterr().err
    assert "OPENIT_MODEL_ERROR_RETENTION_DAYS" in err
    assert "OPENIT_DATABASE_URL" not in err
    assert "SECRET-PW" not in err
