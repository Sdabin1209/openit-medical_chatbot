"""Running and checking the packaged Alembic migrations."""

import asyncio
from importlib import resources

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy.ext.asyncio import create_async_engine


def alembic_config(database_url: str) -> Config:
    """An Alembic config built in code: no ini file, scripts inside the package."""
    config = Config()
    config.set_main_option(
        "script_location", str(resources.files("openit.adapters.db") / "migrations")
    )
    # The value goes through configparser, where a bare percent sign is interpolation.
    config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
    return config


async def upgrade_to_head(database_url: str) -> None:
    # env.py calls asyncio.run, which cannot run inside this loop; a worker thread has none.
    await asyncio.to_thread(command.upgrade, alembic_config(database_url), "head")


async def is_at_head(database_url: str) -> bool:
    expected = set(ScriptDirectory.from_config(alembic_config(database_url)).get_heads())
    engine = create_async_engine(database_url)
    try:
        async with engine.connect() as connection:
            current = await connection.run_sync(
                lambda sync: set(MigrationContext.configure(sync).get_current_heads())
            )
    finally:
        await engine.dispose()
    return current == expected
