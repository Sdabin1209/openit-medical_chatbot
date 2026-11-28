"""The national health screening questionnaire data files.

The directory is found inside the repo, so no external path is involved (§14).
Dataset-backed tests read the training data through OPENIT_DATASET_DIR.
"""

import dataclasses
import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from tools.extract_phrase_tables import build_from_dataset, write_tables

from openit.adapters.questionnaire import (
    JinjaPhraseBook,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.loader import (
    TABLES_FILE,
    LoadedQuestionnaire,
    QuestionnaireFiles,
)
from openit.domain.questionnaire import (
    EnableBehavior,
    EnableCondition,
    Operator,
    SavedValue,
    ValueKind,
)
from tests.questionnaires.expected_form import EXPECTED_ITEMS

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
URL = "https://openit.local/fhir/Questionnaire/national-health-screening"
SPLITS = ("train", "val", "test")

# The beverage-unspecified fields (design §6): A names them as targets but never
# gives them a value, so the training data cannot show their kind or codes.
BEVERAGE_UNSPECIFIED = frozenset({"Q7_1.amount", "Q7_1.unit", "Q7_2.amount", "Q7_2.unit"})


@pytest.fixture(scope="module")
def loaded() -> LoadedQuestionnaire:
    return load_questionnaire(read_questionnaire_dir(DIRECTORY))


def test_loads_without_contract_errors(loaded: LoadedQuestionnaire) -> None:
    assert len(loaded.questionnaire.items) == 31
    assert sum(len(item.fields) for item in loaded.questionnaire.items) == 72
    JinjaPhraseBook(loaded)


def test_identity(loaded: LoadedQuestionnaire) -> None:
    assert loaded.questionnaire.url == URL
    assert loaded.questionnaire.version == "1.0.0"
    assert loaded.questionnaire.title == "건강검진 문진표"


def test_item_order(loaded: LoadedQuestionnaire) -> None:
    expected = [
        *(f"Q1.D{n:02d}" for n in range(1, 12)),
        *(f"Q2.D{n:02d}" for n in range(1, 6)),
        "Q3",
        "Q4",
        "Q4_1",
        "Q5",
        "Q5_1",
        "Q6",
        "Q6_1",
        "Q7",
        "Q7_1",
        "Q7_2",
        "Q8_1",
        "Q8_2",
        "Q9_1",
        "Q9_2",
        "Q10",
    ]
    assert [item.id for item in loaded.questionnaire.items] == expected


def test_enable_conditions(loaded: LoadedQuestionnaire) -> None:
    def eq(key: str, value: SavedValue) -> tuple[EnableCondition, ...]:
        return (EnableCondition(field_key=key, operator=Operator.EQ, value=value),)

    def gt(key: str, value: SavedValue) -> tuple[EnableCondition, ...]:
        return (EnableCondition(field_key=key, operator=Operator.GT, value=value),)

    expected = {
        "Q4_1": eq("Q4.answer", True),
        "Q5_1": eq("Q5.answer", True),
        "Q6_1": eq("Q6.answer", True),
        "Q7_1": eq("Q7.does_not_drink", False),
        "Q7_2": eq("Q7.does_not_drink", False),
        "Q8_2": gt("Q8_1.days", 0),
        "Q9_2": gt("Q9_1.days", 0),
    }
    actual = {item.id: item.conditions for item in loaded.questionnaire.items if item.conditions}
    assert actual == expected
    for item in loaded.questionnaire.items:
        assert item.behavior is EnableBehavior.ALL


def test_reference_items(loaded: LoadedQuestionnaire) -> None:
    assert loaded.phrases.reference_items == {
        "Q5": ("Q4",),
        "Q5_1": ("Q4_1",),
        "Q6": ("Q5",),
        "Q7_2": ("Q7_1",),
        "Q9_1": ("Q8_1",),
        "Q9_2": ("Q8_2",),
        "Q10": ("Q9_1",),
    }


def test_items_carry_their_reference_items(loaded: LoadedQuestionnaire) -> None:
    # Design §8 and research §11: phase-2 domain modules read these from Item.
    references = {item.id: item.references for item in loaded.questionnaire.items}
    assert {item_id: refs for item_id, refs in references.items() if refs} == {
        "Q5": ("Q4",),
        "Q5_1": ("Q4_1",),
        "Q6": ("Q5",),
        "Q7_2": ("Q7_1",),
        "Q9_1": ("Q8_1",),
        "Q9_2": ("Q8_2",),
        "Q10": ("Q9_1",),
    }
    assert references == {
        item_id: loaded.phrases.reference_items.get(item_id, ()) for item_id in references
    }


def test_form_wording(loaded: LoadedQuestionnaire) -> None:
    actual = tuple((item.id, item.prefix, item.text) for item in loaded.questionnaire.items)
    assert actual == EXPECTED_ITEMS


# --- load check on mutated real data -------------------------------------------------
# Each of these loaded once and then failed at runtime (final review C1).


def _mutated_phrases(old: str, new: str) -> QuestionnaireFiles:
    files = read_questionnaire_dir(DIRECTORY)
    assert files.phrases_yaml.count(old) == 1, old
    return dataclasses.replace(files, phrases_yaml=files.phrases_yaml.replace(old, new))


def _rejected(files: QuestionnaireFiles) -> str:
    with pytest.raises(QuestionnaireContractError) as caught:
        load_questionnaire(files)
    return str(caught.value)


def test_typo_in_an_untaken_branch_rejected() -> None:
    message = _rejected(
        _mutated_phrases(
            """render: '{{ "진단 받음" if value else "진단 안 받음" }}'""",
            """render: '{{ "진단 받음" if value else valeu }}'""",
        )
    )
    assert "fields['Q1.*.diagnosed'].render" in message
    assert "valeu" in message


def test_choice_key_typo_rejected() -> None:
    message = _rejected(
        _mutated_phrases(
            '{"current": "지금 피움", "former": "끊음"}',
            '{"current": "지금 피움", "formr": "끊음"}',
        )
    )
    assert "fields['Q4_1.status'].render" in message
    assert "former" in message


def test_sandbox_escape_in_an_untaken_branch_rejected() -> None:
    message = _rejected(
        _mutated_phrases(
            """render: '{{ "5갑 넘게 피운 적 있음" if value else "피운 적 없음" }}'""",
            """render: '{{ "x" if value else "".__class__.__mro__ }}'""",
        )
    )
    assert "fields['Q4.answer'].render" in message
    assert "보안" in message
    assert "__class__" in message


def test_item_attribute_typo_in_an_else_branch_rejected() -> None:
    message = _rejected(
        _mutated_phrases(
            """render: '{{ "지금 약 먹음" if value else "지금 약 안 먹음" }}'""",
            """render: '{{ "지금 약 먹음" if value else item.lable }}'""",
        )
    )
    assert "fields['Q1.*.on_medication'].render" in message
    assert "lable" in message


# --- training data ------------------------------------------------------------------


def _a_rows(root: Path, split: str) -> Iterator[tuple[dict[str, Any], dict[str, Any]]]:
    """(input, output) of each A row, read one line at a time."""
    with (root / f"lora_a_{split}.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                messages = json.loads(line)["messages"]
                yield json.loads(messages[1]["content"]), json.loads(messages[2]["content"])


def _kind(value: SavedValue) -> ValueKind:
    if isinstance(value, bool):
        return ValueKind.BOOLEAN
    if isinstance(value, int):
        return ValueKind.INTEGER
    if isinstance(value, float):
        return ValueKind.DECIMAL
    return ValueKind.CHOICE


@pytest.mark.dataset
def test_items_fields_and_codes_match_training_data(
    dataset_dir: Path, loaded: LoadedQuestionnaire
) -> None:
    question_ids: set[str] = set()
    keys: set[str] = set()
    kinds: defaultdict[str, set[ValueKind]] = defaultdict(set)
    codes: defaultdict[str, set[str]] = defaultdict(set)

    def observe(key: str, value: SavedValue | None) -> None:
        keys.add(key)
        if value is None:
            return
        kinds[key].add(_kind(value))
        if isinstance(value, str):
            codes[key].add(value)

    for split in SPLITS:
        for a_in, a_out in _a_rows(dataset_dir, split):
            question_ids.add(a_in["question_id"])
            for key, entry in a_in["state"].items():
                observe(key, entry["value"])
            for value in a_out.get("values") or []:
                observe(value["key"], value["value"])
            keys.update(a_out.get("targets") or [])

    questionnaire = loaded.questionnaire
    fields = {field.key: field for item in questionnaire.items for field in item.fields}
    assert question_ids == {item.id for item in questionnaire.items}
    assert keys == set(fields)
    assert keys - set(kinds) == BEVERAGE_UNSPECIFIED

    for key, seen in kinds.items():
        # Integers only -> integer; any fraction -> decimal (design §6).
        if seen == {ValueKind.INTEGER, ValueKind.DECIMAL}:
            seen = {ValueKind.DECIMAL}
        assert seen == {fields[key].kind}, key
        assert {choice.code for choice in fields[key].choices} == codes.get(key, set()), key

    # A beverage-unspecified field takes the kind of the same field of the beverages,
    # and every code any beverage has.
    for key in BEVERAGE_UNSPECIFIED:
        item_id, _, name = key.partition(".")
        siblings = [f for f in questionnaire.item(item_id).fields if f.key.endswith(f"].{name}")]
        assert siblings, key
        assert {f.kind for f in siblings} == {fields[key].kind}, key
        sibling_codes = {choice.code for f in siblings for choice in f.choices}
        assert {choice.code for choice in fields[key].choices} == sibling_codes, key


@pytest.mark.dataset
def test_phrase_tables_up_to_date(dataset_dir: Path, tmp_path: Path) -> None:
    out = tmp_path / TABLES_FILE
    write_tables(out, URL, "1.0.0", build_from_dataset(dataset_dir))
    assert out.read_bytes() == (DIRECTORY / TABLES_FILE).read_bytes()


@pytest.mark.dataset
def test_q7_drinking_condition_assumption(dataset_dir: Path) -> None:
    """Q7_1/Q7_2 open on `Q7.does_not_drink = false` (design §6, §11): every output
    that first saves Q7.frequency also saves does_not_drink false, and every output
    that saves it again finds false already saved."""
    first = again = 0
    for split in SPLITS:
        for a_in, a_out in _a_rows(dataset_dir, split):
            saved = {v["key"]: v["value"] for v in a_out.get("values") or [] if v["save"]}
            if "Q7.frequency" not in saved:
                continue
            state = a_in["state"]
            if "Q7.frequency" in state:
                again += 1
                assert state["Q7.does_not_drink"]["value"] is False, a_in
            else:
                first += 1
                assert saved.get("Q7.does_not_drink") is False, a_out
    assert first > 0
    assert again > 0
