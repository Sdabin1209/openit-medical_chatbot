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
