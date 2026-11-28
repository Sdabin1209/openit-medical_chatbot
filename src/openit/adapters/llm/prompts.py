"""Read the model system prompts, which are data kept outside `src/`."""

from dataclasses import dataclass
from pathlib import Path

INTERPRETER_FILE = "interpreter.txt"
COUNSELOR_FILE = "counselor.txt"


@dataclass(frozen=True)
class SystemPrompts:
    interpreter: str
    counselor: str


def _read(directory: Path, name: str) -> str:
    path = directory / name
    try:
        text = path.read_bytes().decode("utf-8")
    except FileNotFoundError:
        raise ValueError(f"system prompt file is missing: {path}") from None
    text = text.removesuffix("\n")
    if not text:
        raise ValueError(f"system prompt file is empty: {name} in {directory}")
    return text


def load_system_prompts(directory: Path) -> SystemPrompts:
    """Read both prompts as UTF-8, dropping one trailing newline from each."""
    return SystemPrompts(
        interpreter=_read(directory, INTERPRETER_FILE),
        counselor=_read(directory, COUNSELOR_FILE),
    )
