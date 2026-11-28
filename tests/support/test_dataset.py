from pathlib import Path

import pytest

from tests.support.dataset import (
    DATASET_ENV,
    DATASET_FILES,
    DatasetDirNotFoundError,
    MissingDatasetFilesError,
    resolve_dataset_dir,
)


def _make_dataset(tmp_path: Path, files: tuple[str, ...] = DATASET_FILES) -> Path:
    for name in files:
        (tmp_path / name).write_text("", encoding="utf-8")
    return tmp_path


def test_env_var_name_is_fixed() -> None:
    assert DATASET_ENV == "OPENIT_DATASET_DIR"


def test_unset_env_returns_none() -> None:
    assert resolve_dataset_dir({}) is None


def test_empty_env_returns_none() -> None:
    assert resolve_dataset_dir({DATASET_ENV: ""}) is None


def test_set_but_nonexistent_dir_fails_loudly(tmp_path: Path) -> None:
    # A configured but wrong path must not look like "not configured" and skip.
    missing = tmp_path / "nope"
    with pytest.raises(DatasetDirNotFoundError) as excinfo:
        resolve_dataset_dir({DATASET_ENV: str(missing)})
    assert DATASET_ENV in str(excinfo.value)
    assert str(missing) in str(excinfo.value)


def test_set_to_a_file_fails_loudly(tmp_path: Path) -> None:
    target = tmp_path / "file.jsonl"
    target.write_text("", encoding="utf-8")
    with pytest.raises(DatasetDirNotFoundError):
        resolve_dataset_dir({DATASET_ENV: str(target)})


def test_complete_dir_is_returned(tmp_path: Path) -> None:
    root = _make_dataset(tmp_path)
    assert resolve_dataset_dir({DATASET_ENV: str(root)}) == root


def test_missing_files_are_all_named(tmp_path: Path) -> None:
    root = _make_dataset(tmp_path, files=DATASET_FILES[1:-1])
    with pytest.raises(MissingDatasetFilesError) as excinfo:
        resolve_dataset_dir({DATASET_ENV: str(root)})
    message = str(excinfo.value)
    assert "lora_a_train.jsonl" in message
    assert "lora_b_test.jsonl" in message


@pytest.mark.dataset
def test_dataset_marker_is_registered() -> None:
    # Under --strict-markers an unregistered marker fails at collection time.
    assert True


@pytest.mark.dataset
def test_dataset_dir_fixture_points_at_complete_dataset(dataset_dir: Path) -> None:
    for name in DATASET_FILES:
        assert (dataset_dir / name).is_file()
