import os
from pathlib import Path

import pytest

from tests.support.dataset import DATASET_ENV, resolve_dataset_dir


@pytest.fixture(scope="session")
def dataset_dir() -> Path:
    root = resolve_dataset_dir(os.environ)
    if root is None:
        pytest.skip(f"{DATASET_ENV} is not set to a dataset directory")
    return root


# Container-test fixtures, registered for every test directory.
from tests.support.browser import browser_server  # noqa: E402,F401
from tests.support.keycloak import keycloak, keycloak_url  # noqa: E402,F401
from tests.support.postgres import postgres_container, postgres_url  # noqa: E402,F401
