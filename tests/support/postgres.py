"""A throwaway PostgreSQL for container tests: one container per session, one database per test."""

import os
import uuid
from collections.abc import AsyncIterator, Iterator

import asyncpg
import pytest
import pytest_asyncio
from docker.errors import DockerException
from testcontainers.community.postgres import PostgresContainer
from testcontainers.core.docker_client import DockerClient

IMAGE_ENV = "OPENIT_TEST_POSTGRES_IMAGE"
DEFAULT_IMAGE = "postgres:18"
_DRIVER_PREFIX = "postgresql+asyncpg://"


def _dsn(sqlalchemy_url: str) -> str:
    return "postgresql://" + sqlalchemy_url.removeprefix(_DRIVER_PREFIX)


def _docker_unreachable() -> str | None:
    """Why the Docker daemon cannot be reached, or None when it answers.

    Only this probe may turn a failure into a skip. It names no image, so it can fail
    only on the daemon itself; a bad image or a failed pull or start comes later, from
    the container, and fails the tests.
    """
    try:
        # testcontainers' own client resolves the Docker host the way the container will.
        DockerClient().client.ping()
    except (DockerException, OSError) as error:  # requests' connection errors are OSErrors
        return f"{type(error).__name__}: {error}"
    return None


@pytest.fixture(scope="session")
def postgres_container() -> Iterator[PostgresContainer]:
    unreachable = _docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    container = PostgresContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE), driver="asyncpg")
    container.start()
    try:
        yield container
    finally:
        container.stop()


@pytest_asyncio.fixture
async def postgres_url(postgres_container: PostgresContainer) -> AsyncIterator[str]:
    """A SQLAlchemy asyncpg URL of a new empty database, dropped after the test."""
    admin_url = postgres_container.get_connection_url()
    name = f"t_{uuid.uuid4().hex}"
    admin = await asyncpg.connect(_dsn(admin_url))
    try:
        await admin.execute(f'CREATE DATABASE "{name}"')
    finally:
        await admin.close()
    try:
        yield admin_url.rsplit("/", 1)[0] + "/" + name
    finally:
        admin = await asyncpg.connect(_dsn(admin_url))
        try:
            await admin.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        finally:
            await admin.close()
