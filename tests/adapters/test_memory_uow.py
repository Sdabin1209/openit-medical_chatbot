"""The storage contract suite over the in-memory unit of work."""

import pytest

from openit.domain.ports import UnitOfWorkFactory
from tests.support.memory_uow import memory_uow_factory
from tests.support.uow_contract import *  # noqa: F403


@pytest.fixture
def uow_factory() -> UnitOfWorkFactory:
    return memory_uow_factory()
