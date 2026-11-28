"""The phrase data reproduces the B-input phrases of every training row (design §11).

Pairs share a scenario_id. B rows with no A row are the LIMIT_REACHED skips and the
START greetings (research §1, §8, §10); their phrases come from table lookups alone.
The only known difference is the previous/current of a REDIRECT after a CONFIRM,
which A's input does not carry (research §6); those rows compare their other keys.
"""

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from openit.adapters.questionnaire import (
    JinjaPhraseBook,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.adapters.questionnaire.loader import LoadedQuestionnaire
from tests.support.b_input_emulation import expected_phrase_fields, is_confirm_redirect

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
PHRASE_KEYS = ("topic", "known", "ask", "hold", "previous", "current")
UNCARRIED_KEYS = ("previous", "current")
LIMIT_REASON = "LIMIT_REACHED"
START_ACTION = "START"
# The skipped item is the scenario's item: `c_{item}_P{nn}_limit_skip_…_bonly`.
LIMIT_SCENARIO = re.compile(r"^c_(?P<item>.+?)_P\d+_")
SHOWN = 20

# Row counts from research §1 and §6, so a run that reads fewer rows cannot pass.
# "a_only" counts the A rows left without a B row after pairing.
EXPECTED_COUNTS = {
    "train": {"pairs": 53_335, "limit": 657, "start": 94, "confirm_redirect": 812, "a_only": 2_400},
    "val": {"pairs": 5_939, "limit": 84, "start": 12, "confirm_redirect": 102, "a_only": 300},
    "test": {"pairs": 6_543, "limit": 86, "start": 13, "confirm_redirect": 93, "a_only": 300},
}

MISSING = "<no key>"


@dataclass(frozen=True)
class Difference:
    scenario_id: str
    key: str
    expected: str
    actual: str


def _rows(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row: dict[str, Any] = json.loads(line)
                yield row


def _load_a(root: Path, split: str) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    """scenario_id -> (input, output) of every A row."""
    rows: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for row in _rows(root / f"lora_a_{split}.jsonl"):
        messages = row["messages"]
        rows[row["scenario_id"]] = (
            json.loads(messages[1]["content"]),
            json.loads(messages[2]["content"]),
        )
    return rows


def _compare(
    scenario_id: str, expected: dict[str, str], b_input: dict[str, Any]
) -> list[Difference]:
    actual = {key: b_input[key] for key in PHRASE_KEYS if key in b_input}
    return [
        Difference(scenario_id, key, expected.get(key, MISSING), actual.get(key, MISSING))
        for key in PHRASE_KEYS
        if expected.get(key, MISSING) != actual.get(key, MISSING)
    ]


@pytest.fixture(scope="module")
def loaded() -> LoadedQuestionnaire:
    return load_questionnaire(read_questionnaire_dir(DIRECTORY))


@pytest.mark.dataset
@pytest.mark.parametrize("split", list(EXPECTED_COUNTS))
def test_phrases_reproduce_training_pairs(
    dataset_dir: Path, loaded: LoadedQuestionnaire, split: str
) -> None:
    book = JinjaPhraseBook(loaded)
    questionnaire = loaded.questionnaire
    item_ids = {item.id for item in questionnaire.items}
    first_item = questionnaire.items[0].id
    a_rows = _load_a(dataset_dir, split)
    counts = dict.fromkeys(EXPECTED_COUNTS[split], 0)
    differences: list[Difference] = []

    for row in _rows(dataset_dir / f"lora_b_{split}.jsonl"):
        scenario_id = row["scenario_id"]
        b_input: dict[str, Any] = json.loads(row["messages"][1]["content"])
        if b_input["action"] == START_ACTION:
            counts["start"] += 1
            expected = {"topic": book.topic(first_item)}
        elif scenario_id in a_rows:
            counts["pairs"] += 1
            a_input, a_output = a_rows.pop(scenario_id)
            expected = expected_phrase_fields(a_input, a_output, book)
            if is_confirm_redirect(a_input, a_output):
                counts["confirm_redirect"] += 1
                # Not reproducible from A's input: require the keys, skip the values.
                b_input = dict(b_input)
                for key in UNCARRIED_KEYS:
                    if b_input.pop(key, None) is None:
                        differences.append(Difference(scenario_id, key, "<any>", MISSING))
        elif b_input.get("reason") == LIMIT_REASON:
            counts["limit"] += 1
            match = LIMIT_SCENARIO.match(scenario_id)
            item_id = match["item"] if match else ""
            if item_id not in item_ids:
                differences.append(Difference(scenario_id, "scenario_id", "c_{item}_…", ""))
                continue
            fields = [field.key for field in questionnaire.item(item_id).fields]
            expected = {
                "topic": book.topic(item_id),
                "known": "",
                "hold": book.hold(fields, limit_reached=True),
            }
        else:
            differences.append(Difference(scenario_id, "scenario_id", "an A row", MISSING))
            continue
        differences.extend(_compare(scenario_id, expected, b_input))

    counts["a_only"] = len(a_rows)
    rows = len({difference.scenario_id for difference in differences})
    shown = "\n".join(
        f"{d.scenario_id} {d.key}: expected {d.expected!r}, actual {d.actual!r}"
        for d in differences[:SHOWN]
    )
    assert rows == 0, f"{split}: {rows} rows differ ({len(differences)} keys)\n{shown}"
    assert counts == EXPECTED_COUNTS[split]
