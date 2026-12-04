"""The national health screening questionnaire data files.

The directory is found inside the repo, so no external path is involved (§14).
Dataset-backed tests read the training data through OPENIT_DATASET_DIR.
"""

import json
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from tools.extract_phrase_tables import build_from_dataset

from openit.adapters.questionnaire import (
    DataPhraseBook,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.adapters.questionnaire.loader import LoadedQuestionnaire
from openit.domain.enablement import enablement
from openit.domain.types import (
    EnableBehavior,
    EnableCondition,
    Enablement,
    Operator,
    SavedValue,
    ValueKind,
)
from tests.questionnaires.expected_form import (
    EXPECTED_CHOICES,
    EXPECTED_ITEMS,
    Q1_SENTENCE,
    Q2_SENTENCE,
)

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
URL = "https://openit.local/fhir/Questionnaire/national-health-screening"
VERSION = "1.3.0"
SPLITS = ("train", "val", "test")


@pytest.fixture(scope="module")
def loaded() -> LoadedQuestionnaire:
    return load_questionnaire(read_questionnaire_dir(DIRECTORY))


def test_loads_without_contract_errors(loaded: LoadedQuestionnaire) -> None:
    assert len(loaded.questionnaire.items) == 31
    assert sum(len(item.fields) for item in loaded.questionnaire.items) == 72
    book = DataPhraseBook(loaded)
    for item in loaded.questionnaire.items:
        assert book.topic(item.id)
        assert book.question(item.id)
        assert book.label(item.id)
        assert book.label(item.id) in book.revisit_utterance(item.id)


def test_identity(loaded: LoadedQuestionnaire) -> None:
    assert loaded.questionnaire.url == URL
    assert loaded.questionnaire.version == VERSION
    assert loaded.questionnaire.title == "건강검진 문진표"


def test_closing_is_a_fixed_sentence(loaded: LoadedQuestionnaire) -> None:
    assert DataPhraseBook(loaded).closing() == "문진이 모두 끝났습니다. 협조해 주셔서 감사합니다."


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

    def ne(key: str, value: SavedValue) -> tuple[EnableCondition, ...]:
        return (EnableCondition(field_key=key, operator=Operator.NE, value=value),)

    drinking = gt("Q7.frequency", 0) + ne("Q7.does_not_drink", True)
    expected = {
        "Q4_1": eq("Q4.answer", True),
        "Q5_1": eq("Q5.answer", True),
        "Q6_1": eq("Q6.answer", True),
        "Q7_1": drinking,
        "Q7_2": drinking,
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


def test_drinking_condition(loaded: LoadedQuestionnaire) -> None:
    # Correction design §9.6: Q7.frequency > 0 and Q7.does_not_drink != true, all.
    questionnaire = loaded.questionnaire
    cases: list[tuple[dict[str, SavedValue], Enablement]] = [
        ({"Q7.frequency": 2}, Enablement.ENABLED),
        ({"Q7.frequency": 2, "Q7.does_not_drink": False}, Enablement.ENABLED),
        ({"Q7.frequency": 2, "Q7.does_not_drink": True}, Enablement.NOT_APPLICABLE),
        ({}, Enablement.PARENT_UNANSWERED),
        ({"Q7.frequency": 0}, Enablement.NOT_APPLICABLE),
        # "Doesn't drink" decides even with no frequency (Kleene AND).
        ({"Q7.does_not_drink": True}, Enablement.NOT_APPLICABLE),
        ({"Q7.frequency": 0, "Q7.does_not_drink": True}, Enablement.NOT_APPLICABLE),
    ]
    for item_id in ("Q7_1", "Q7_2"):
        item = questionnaire.item(item_id)
        for saved, expected in cases:
            assert enablement(item, questionnaire, saved) is expected, (item_id, saved)


def test_every_beverage_offers_four_units(loaded: LoadedQuestionnaire) -> None:
    units = [
        field
        for item_id in ("Q7_1", "Q7_2")
        for field in loaded.questionnaire.item(item_id).fields
        if field.key.endswith(".unit")
    ]
    assert len(units) == 12
    for field in units:
        assert tuple(c.code for c in field.choices) == ("glass", "bottle", "can", "cc"), field.key
        assert tuple(c.display for c in field.choices) == ("잔", "병", "캔", "cc"), field.key


def test_q6_1_offers_none(loaded: LoadedQuestionnaire) -> None:
    choices = loaded.questionnaire.field("Q6_1.use_pattern").choices
    assert [(c.code, c.display) for c in choices] == [
        ("none", "아니요"),
        ("days_1_2", "월 1-2일"),
        ("days_3_9", "월 3-9일"),
        ("days_10_29", "월 10-29일"),
        ("daily", "매일"),
    ]


def test_description_records_form_differences() -> None:
    # Every difference from the form is written down: per-disease Q1/Q2 items, the
    # beverage-unspecified fields, minute storage (shown by the page split), and the
    # two added branches.
    description = json.loads((DIRECTORY / "questionnaire.json").read_text(encoding="utf-8"))[
        "description"
    ]
    for mark in (
        "**1번, 2번:**",
        "`note.q1`",
        "`note.q2`",
        "`Q7_1.amount`",
        "`Q7_1.unit`",
        "`Q7_2.amount`",
        "`Q7_2.unit`",
        "**8-2번, 9-2번:**",
        "`duration_minutes`",
        "`split`",
        "`Q7.frequency` > 0",
        "`Q7.does_not_drink` != true",
        "8-1·9-1번이 0일이면",
    ):
        assert mark in description, mark


def test_form_wording(loaded: LoadedQuestionnaire) -> None:
    actual = tuple((item.id, item.prefix, item.text) for item in loaded.questionnaire.items)
    assert actual == EXPECTED_ITEMS


# Q103: B carries the question into its reply nearly verbatim, so the questions are speech
# with the official form's meaning. Each must still carry the terms that make it that item.
QUESTION_TERMS: dict[str, tuple[str, ...]] = {
    "Q1.D01": ("뇌졸중", "진단", "약"),
    "Q1.D02": ("심근경색", "협심증", "진단", "약"),
    "Q1.D03": ("고혈압", "진단", "약"),
    "Q1.D04": ("당뇨병", "진단", "약"),
    "Q1.D05": ("이상지질혈증", "진단", "약"),
    "Q1.D06": ("폐결핵", "진단", "약"),
    "Q1.D07": ("우울증", "진단", "약"),
    "Q1.D08": ("조기정신증", "진단", "약"),
    "Q1.D09": ("C형간염", "진단", "약"),
    "Q1.D10": ("만성폐쇄성폐질환", "진단", "약"),
    "Q1.D11": ("암", "진단", "약"),
    "Q2.D01": ("부모", "형제자매", "뇌졸중", "앓", "돌아가신"),
    "Q2.D02": ("부모", "형제자매", "심근경색", "협심증", "앓", "돌아가신"),
    "Q2.D03": ("부모", "형제자매", "고혈압", "앓", "돌아가신"),
    "Q2.D04": ("부모", "형제자매", "당뇨병", "앓", "돌아가신"),
    "Q2.D05": ("부모", "형제자매", "암", "앓", "돌아가신"),
    "Q3": ("B형간염", "보유자"),
    "Q4": ("일반담배", "5갑", "100개비"),
    "Q4_1": ("지금", "일반담배"),
    "Q5": ("궐련형 전자담배", "가열담배"),
    "Q5_1": ("지금", "궐련형 전자담배"),
    "Q6": ("액상형 전자담배",),
    "Q6_1": ("최근 한 달", "액상형 전자담배"),
    "Q7": ("술", "자주"),
    "Q7_1": ("술", "드시는 날", "보통"),
    "Q7_2": ("가장 많이",),
    "Q8_1": ("고강도", "일주일", "며칠"),
    "Q8_2": ("고강도", "하루", "몇 시간"),
    "Q9_1": ("중강도", "일주일", "며칠"),
    "Q9_2": ("중강도", "하루", "몇 시간"),
    "Q10": ("근력 운동", "며칠"),
}


def test_questions_are_conversational_with_the_form_meaning(loaded: LoadedQuestionnaire) -> None:
    questions = loaded.phrases.questions
    assert set(questions) == {item_id for item_id, _, _ in EXPECTED_ITEMS} == set(QUESTION_TERMS)
    for item_id, question in questions.items():
        missing = [term for term in QUESTION_TERMS[item_id] if term not in question]
        assert not missing, f"{item_id}: {question!r} lacks {missing}"
        assert question.endswith("?"), f"{item_id}: {question!r} is not a question"
        # Speech, not the form's table sentence (Q103).
        assert Q1_SENTENCE not in question and Q2_SENTENCE not in question, item_id


def test_choice_phrases_are_the_form_displays(loaded: LoadedQuestionnaire) -> None:
    # Q81: the form is the source. A choice's phrase is its display in the body,
    # which test_form_choices pins to the form.
    questionnaire = loaded.questionnaire
    book = DataPhraseBook(loaded)
    checked = 0
    for item in questionnaire.items:
        for field in item.fields:
            for choice in field.choices:
                assert book.display(field.key, choice.code) == choice.display, (
                    field.key,
                    choice.code,
                )
                checked += 1
    assert checked == sum(len(choices) for choices in EXPECTED_CHOICES.values())


def test_form_choices(loaded: LoadedQuestionnaire) -> None:
    actual = {
        field.key: tuple(choice.display for choice in field.choices)
        for item in loaded.questionnaire.items
        for field in item.fields
        if field.kind is ValueKind.CHOICE
    }
    assert actual == EXPECTED_CHOICES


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


# The kinds a saved value of each training kind may be stored in: an integer also
# fits a decimal field.
_FITTING_KINDS: dict[ValueKind, frozenset[ValueKind]] = {
    ValueKind.BOOLEAN: frozenset({ValueKind.BOOLEAN}),
    ValueKind.INTEGER: frozenset({ValueKind.INTEGER, ValueKind.DECIMAL}),
    ValueKind.DECIMAL: frozenset({ValueKind.DECIMAL}),
    ValueKind.CHOICE: frozenset({ValueKind.CHOICE}),
}


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS)
def test_training_codes_are_in_questionnaire(
    dataset_dir: Path, loaded: LoadedQuestionnaire, split: str
) -> None:
    """Every question ID, field key and choice code of the training data is in the
    body, with a value kind that fits. The body may offer more (Q81)."""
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

    for a_in, a_out in _a_rows(dataset_dir, split):
        question_ids.add(a_in["question_id"])
        for key, entry in a_in["state"].items():
            observe(key, entry["value"])
        for value in a_out.get("values") or []:
            observe(value["key"], value["value"])
        keys.update(a_out.get("targets") or [])

    questionnaire = loaded.questionnaire
    fields = {field.key: field for item in questionnaire.items for field in item.fields}
    assert question_ids
    assert question_ids <= {item.id for item in questionnaire.items}
    assert keys <= set(fields)
    for key, seen in kinds.items():
        for kind in seen:
            assert fields[key].kind in _FITTING_KINDS[kind], (key, kind)
        assert codes.get(key, set()) <= {choice.code for choice in fields[key].choices}, key


@pytest.mark.dataset
def test_extracted_tables_cover_the_body_items(
    dataset_dir: Path, loaded: LoadedQuestionnaire
) -> None:
    """The tool seeds a topic and a label for exactly the body's items. Its strings
    are not compared with phrase-tables.yaml: topic and label are editable data
    (Q80, Q81; audit P12)."""
    items = build_from_dataset(dataset_dir)
    assert set(items) == {item.id for item in loaded.questionnaire.items}
    for item_id, phrases in items.items():
        assert phrases.topic.strip(), item_id
        assert phrases.label.strip(), item_id


@pytest.mark.dataset
def test_phrase_reasons_are_trained_reasons(dataset_dir: Path, loaded: LoadedQuestionnaire) -> None:
    """Every reason the phrases name (ask_by_reason, compare_items) is a reason model
    A was trained to output. The training data is the model's vocabulary here."""
    phrases = loaded.phrases
    named = set(phrases.compare_items)
    for field_phrases in phrases.fields.values():
        named.update(field_phrases.ask_by_reason)
    assert named
    trained = {a_out["reason"] for _, a_out in _a_rows(dataset_dir, "train") if a_out.get("reason")}
    assert named <= trained, sorted(named - trained)
