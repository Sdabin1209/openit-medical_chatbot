"""Locate the training dataset for dataset-backed tests.

The dataset lives outside version control, so its location comes only from the
environment (requirements §14). Tests skip when it is not configured, but fail
loudly when it is configured wrongly or incompletely, so a silently skipped
reproduction test cannot pass for a run that never happened.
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


class DatasetDirNotFoundError(FileNotFoundError):
    """The dataset variable is set but does not point at a directory."""

    def __init__(self, raw: str) -> None:
        resolved = Path(raw).resolve()
        super().__init__(f"{DATASET_ENV}={raw!r} is not a directory (resolved: {resolved})")
        self.raw = raw


class MissingDatasetFilesError(FileNotFoundError):
    """The configured dataset directory lacks some expected files."""

    def __init__(self, root: Path, missing: list[str]) -> None:
        super().__init__(f"{DATASET_ENV}={root} is missing: {', '.join(missing)}")
        self.root = root
        self.missing = missing


def resolve_dataset_dir(environ: Mapping[str, str]) -> Path | None:
    """Return the dataset directory, or None when the variable is unset or empty.

    A set variable that does not point at a complete dataset directory is a
    misconfiguration and raises instead of skipping.
    """
    raw = environ.get(DATASET_ENV, "")
    if not raw:
        return None
    root = Path(raw)
    if not root.is_dir():
        raise DatasetDirNotFoundError(raw)
    missing = [name for name in DATASET_FILES if not (root / name).is_file()]
    if missing:
        raise MissingDatasetFilesError(root, missing)
    return root
