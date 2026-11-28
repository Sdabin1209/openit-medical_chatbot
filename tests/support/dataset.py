"""Locate the training dataset for dataset-backed tests.

The dataset lives outside version control, so its location comes only from the
environment (requirements §14). Tests skip when it is not configured, but fail
loudly when it is configured and incomplete, so a silently skipped reproduction
test cannot pass for a run that never happened.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Final

DATASET_ENV: Final = "OPENIT_DATASET_DIR"
DATASET_FILES: Final[tuple[str, ...]] = (
    "lora_a_train.jsonl",
    "lora_a_val.jsonl",
    "lora_a_test.jsonl",
    "lora_b_train.jsonl",
    "lora_b_val.jsonl",
    "lora_b_test.jsonl",
)


class MissingDatasetFilesError(FileNotFoundError):
    """The configured dataset directory lacks some expected files."""

    def __init__(self, root: Path, missing: list[str]) -> None:
        super().__init__(f"{DATASET_ENV}={root} is missing: {', '.join(missing)}")
        self.root = root
        self.missing = missing


def resolve_dataset_dir(environ: Mapping[str, str]) -> Path | None:
    """Return the dataset directory, or None when it is not configured."""
    raw = environ.get(DATASET_ENV, "")
    if not raw:
        return None
    root = Path(raw)
    if not root.is_dir():
        return None
    missing = [name for name in DATASET_FILES if not (root / name).is_file()]
    if missing:
        raise MissingDatasetFilesError(root, missing)
    return root
