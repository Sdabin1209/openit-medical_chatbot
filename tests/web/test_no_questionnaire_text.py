"""The web source holds no questionnaire words: the form is drawn from the server's view (Q88)."""

import json
from pathlib import Path
from typing import Any

import yaml

from tests.questionnaires.test_national_health_screening import DIRECTORY

ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = ROOT / "web" / "src"
MIN_LENGTH = 4
# Images hold pixels, not text: there is nothing in them to search.
BINARY_SUFFIXES = frozenset({".png"})


def _walk_items(items: list[dict[str, Any]]) -> list[str]:
    words: list[str] = []
    for item in items:
        text = item.get("text")
        if isinstance(text, str):
            words.append(text)
        for option in item.get("answerOption", []):
            words.append(option["valueCoding"]["display"])
        words.extend(_walk_items(item.get("item", [])))
    return words


def _strings(node: Any) -> list[str]:
    if isinstance(node, str):
        return [node]
    if isinstance(node, dict):
        return [s for value in node.values() for s in _strings(value)]
    if isinstance(node, list):
        return [s for value in node for s in _strings(value)]
    return []


def _questionnaire_words() -> set[str]:
    data = json.loads((DIRECTORY / "questionnaire.json").read_text(encoding="utf-8"))
    words = [data["title"], *_walk_items(data["item"])]
    phrases = yaml.safe_load((DIRECTORY / "phrases.yaml").read_text(encoding="utf-8"))
    page = _strings(phrases.get("page", {}))
    choices = [
        s
        for field in phrases.get("fields", {}).values()
        if isinstance(field, dict)
        for s in _strings(field.get("choices", {}))
    ]
    return {w for w in [*words, *page, *choices] if len(w) >= MIN_LENGTH}


def test_web_source_has_no_questionnaire_words() -> None:
    words = _questionnaire_words()
    assert words, "the questionnaire gave no words to look for"
    found: list[str] = []
    for path in sorted(WEB_SRC.rglob("*")):
        if not path.is_file() or path.name == "schema.d.ts" or path.suffix in BINARY_SUFFIXES:
            continue
        text = path.read_text(encoding="utf-8")
        found.extend(f"{path.relative_to(ROOT)}: {w!r}" for w in sorted(words) if w in text)
    assert found == []
