"""The storage contract suite over the in-memory unit of work."""

import pytest

from openit.domain.ports import UnitOfWorkFactory
from tests.support import uow_contract
from tests.support.memory_uow import memory_uow_factory
from tests.support.uow_contract import *  # noqa: F403


@pytest.fixture
def uow_factory() -> UnitOfWorkFactory:
    return memory_uow_factory()


def test_shared_suite_exports_every_contract_test() -> None:
    # The star import above takes only `__all__`; a contract test missing from it would
    # be skipped by both storages without a word (ruling R4).
    defined = {
        name
        for name, value in vars(uow_contract).items()
        if name.startswith("test_contract_") and callable(value)
    }
    assert set(uow_contract.__all__) == defined
    assert len(uow_contract.__all__) == len(defined)
