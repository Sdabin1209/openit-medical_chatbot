import json
from pathlib import Path

import pytest

from openit.adapters.llm.prompts import SystemPrompts, load_system_prompts

PROMPTS_DIR = (
    Path(__file__).resolve().parents[3] / "model-prompts" / "national-health-screening-1118"
)
SPLITS = ("train", "val", "test")


def _write(directory: Path, interpreter: str | None, counselor: str | None) -> None:
    if interpreter is not None:
        (directory / "interpreter.txt").write_bytes(interpreter.encode("utf-8"))
    if counselor is not None:
        (directory / "counselor.txt").write_bytes(counselor.encode("utf-8"))


def test_loads_both_prompts(tmp_path: Path) -> None:
    _write(tmp_path, "interpreter text", "counselor text")
    assert load_system_prompts(tmp_path) == SystemPrompts(
        interpreter="interpreter text", counselor="counselor text"
    )


def test_strips_one_trailing_newline_only(tmp_path: Path) -> None:
    _write(tmp_path, "a\n\n", "b\n")
    prompts = load_system_prompts(tmp_path)
    assert prompts.interpreter == "a\n"
    assert prompts.counselor == "b"


@pytest.mark.parametrize("missing", ["interpreter", "counselor"])
def test_missing_or_empty_file_rejected(tmp_path: Path, missing: str) -> None:
    _write(tmp_path, "x", "y")
    (tmp_path / f"{missing}.txt").unlink()
    with pytest.raises(ValueError, match=f"{missing}.txt"):
        load_system_prompts(tmp_path)
    (tmp_path / f"{missing}.txt").write_text("\n", encoding="utf-8")
    with pytest.raises(ValueError, match=f"{missing}.txt"):
        load_system_prompts(tmp_path)


def _system_messages(path: Path) -> set[str]:
    found: set[str] = set()
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            messages = json.loads(line)["messages"]
            found.add(next(m["content"] for m in messages if m["role"] == "system"))
    return found


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS)
@pytest.mark.parametrize("model", ["a", "b"])
def test_prompts_equal_training_system_messages(dataset_dir: Path, model: str, split: str) -> None:
    prompts = load_system_prompts(PROMPTS_DIR)
    expected = prompts.interpreter if model == "a" else prompts.counselor
    assert _system_messages(dataset_dir / f"lora_{model}_{split}.jsonl") == {expected}
