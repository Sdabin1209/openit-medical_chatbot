"""The database tables and the packaged Alembic migrations, against a real PostgreSQL."""

import asyncio
import subprocess
import zipfile
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

from openit.adapters.db import tables
from openit.adapters.db.migrate import alembic_config, is_at_head, upgrade_to_head

pytestmark = pytest.mark.integration

EXPECTED_TABLES = {
    "questionnaire_versions",
    "sessions",
    "turns",
    "model_errors",
    "web_sessions",
    "api_keys",
}
ACCOUNTS_TABLES = {"web_sessions", "api_keys"}


async def _table_names(url: str) -> set[str]:
    engine = create_async_engine(url)
    try:
        async with engine.connect() as connection:
            names = await connection.run_sync(lambda sync: set(inspect(sync).get_table_names()))
    finally:
        await engine.dispose()
    return names


@pytest.mark.asyncio
async def test_upgrade_creates_tables(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)

    assert await _table_names(postgres_url) >= EXPECTED_TABLES


@pytest.mark.asyncio
async def test_upgrade_creates_0002_tables(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    assert await _table_names(postgres_url) >= ACCOUNTS_TABLES

    # Downgrading one step drops exactly the accounts tables.
    await asyncio.to_thread(command.downgrade, alembic_config(postgres_url), "0001")
    names = await _table_names(postgres_url)
    assert not ACCOUNTS_TABLES & names
    assert names >= EXPECTED_TABLES - ACCOUNTS_TABLES


@pytest.mark.asyncio
async def test_downgrade_to_base_and_back(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    config = alembic_config(postgres_url)

    await asyncio.to_thread(command.downgrade, config, "base")
    assert not EXPECTED_TABLES & await _table_names(postgres_url)

    await upgrade_to_head(postgres_url)
    assert await _table_names(postgres_url) >= EXPECTED_TABLES


@pytest.mark.asyncio
async def test_is_at_head_false_before_and_true_after_upgrade(postgres_url: str) -> None:
    assert await is_at_head(postgres_url) is False

    await upgrade_to_head(postgres_url)

    assert await is_at_head(postgres_url) is True


@pytest.mark.asyncio
async def test_migration_matches_metadata(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)

    engine = create_async_engine(postgres_url)
    try:
        async with engine.connect() as connection:
            diff = await connection.run_sync(
                lambda sync: compare_metadata(MigrationContext.configure(sync), tables.metadata)
            )
    finally:
        await engine.dispose()

    assert diff == []


def test_migration_scripts_are_packaged(tmp_path: Path) -> None:
    subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        check=True,
        capture_output=True,
    )
    (wheel,) = tmp_path.glob("openit-*.whl")

    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())

    for expected in (
        "openit/adapters/db/migrations/env.py",
        "openit/adapters/db/migrations/script.py.mako",
        "openit/adapters/db/migrations/versions/0001_initial.py",
        "openit/adapters/db/migrations/versions/0002_accounts.py",
    ):
        assert expected in names
