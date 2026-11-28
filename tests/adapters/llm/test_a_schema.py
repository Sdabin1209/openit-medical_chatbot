import json
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator

from openit.adapters.llm.a_schema import build_a_schema
from openit.adapters.questionnaire.loader import load_questionnaire, read_questionnaire_dir
from openit.domain.types import END_ITEM, Action, Questionnaire, ValueKind

ROOT = Path(__file__).resolve().parents[3]
MINI = ROOT / "tests" / "adapters" / "questionnaire" / "fixtures" / "mini"
REAL = ROOT / "questionnaires" / "national-health-screening"
SPLITS = ("train", "val", "test")


def _questionnaire(path: Path) -> Questionnaire:
    return load_questionnaire(read_questionnaire_dir(path)).questionnaire


def _value_branches(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        b["properties"]["key"]["const"]: b for b in schema["properties"]["values"]["items"]["anyOf"]
    }


def test_top_level_properties_sorted_and_required() -> None:
    schema = build_a_schema(_questionnaire(MINI))
    assert list(schema["properties"]) == [
        "action",
        "next_item",
        "note",
        "reason",
        "targets",
        "values",
    ]
    assert schema["required"] == ["action", "next_item", "values"]
    assert schema["additionalProperties"] is False
    assert schema["type"] == "object"
    assert schema["properties"]["action"]["enum"] == [a.value for a in Action]
    assert schema["properties"]["note"] == {"type": "string"}
    assert schema["properties"]["reason"] == {"type": "string"}


def test_next_item_enum_is_items_plus_end() -> None:
    questionnaire = _questionnaire(MINI)
    schema = build_a_schema(questionnaire)
    assert schema["properties"]["next_item"]["enum"] == [i.id for i in questionnaire.items] + [
        END_ITEM
    ]


def test_targets_is_array_of_field_keys() -> None:
    questionnaire = _questionnaire(MINI)
    keys = [f.key for i in questionnaire.items for f in i.fields]
    assert build_a_schema(questionnaire)["properties"]["targets"] == {
        "type": "array",
        "items": {"enum": keys},
    }


def test_value_item_per_field_with_kind() -> None:
    questionnaire = _questionnaire(MINI)
    schema = build_a_schema(questionnaire)
    branches = _value_branches(schema)
    fields = [f for i in questionnaire.items for f in i.fields]
    assert list(branches) == [f.key for f in fields]
    kinds = {f.kind for f in fields}
    assert kinds == set(ValueKind)
    expected = {
        ValueKind.BOOLEAN: {"type": "boolean"},
        ValueKind.INTEGER: {"type": "integer"},
        ValueKind.DECIMAL: {"type": "number"},
    }
    for f in fields:
        branch = branches[f.key]
        kind_schema = (
            {"enum": [c.code for c in f.choices]}
            if f.kind is ValueKind.CHOICE
            else expected[f.kind]
        )
        assert branch["properties"]["value"] == {"anyOf": [kind_schema, {"type": "null"}]}
        assert list(branch["properties"]) == ["key", "precision", "save", "status", "value"]
        assert branch["required"] == ["key", "precision", "save", "status", "value"]
        assert branch["additionalProperties"] is False
        assert branch["type"] == "object"


def test_choice_field_allows_only_its_codes_or_null() -> None:
    schema = build_a_schema(_questionnaire(MINI))
    validator = Draft202012Validator(schema)

    def out(key: str, value: object) -> dict[str, Any]:
        return {
            "action": "NEXT",
            "next_item": END_ITEM,
            "values": [
                {"key": key, "value": value, "precision": "exact", "status": "x", "save": True}
            ],
        }

    assert validator.is_valid(out("Q4_1.period", "short"))
    assert validator.is_valid(out("Q4_1.period", None))
    assert not validator.is_valid(out("Q4_1.period", "other"))
    assert not validator.is_valid(out("Q4_1.years", "short"))


def test_schema_is_valid_draft_2020_12() -> None:
    for path in (MINI, REAL):
        Draft202012Validator.check_schema(build_a_schema(_questionnaire(path)))


def test_status_and_precision_are_plain_strings() -> None:
    for branch in _value_branches(build_a_schema(_questionnaire(MINI))).values():
        assert branch["properties"]["status"] == {"type": "string"}
        assert branch["properties"]["precision"] == {"type": "string"}
        assert branch["properties"]["save"] == {"type": "boolean"}


def test_no_cross_field_rules_and_no_refs() -> None:
    text = json.dumps(build_a_schema(_questionnaire(MINI)))
    for banned in (
        "if",
        "then",
        "else",
        "dependentRequired",
        "dependentSchemas",
        "$ref",
        "$defs",
        "allOf",
        "oneOf",
        "not",
    ):
        assert f'"{banned}"' not in text


@pytest.mark.dataset
@pytest.mark.parametrize("split", SPLITS)
def test_all_training_a_outputs_validate(dataset_dir: Path, split: str) -> None:
    validator = Draft202012Validator(build_a_schema(_questionnaire(REAL)))
    path = dataset_dir / f"lora_a_{split}.jsonl"
    with path.open(encoding="utf-8") as lines:
        for number, line in enumerate(lines, start=1):
            messages = json.loads(line)["messages"]
            output = json.loads(next(m["content"] for m in messages if m["role"] == "assistant"))
            error = next(iter(validator.iter_errors(output)), None)
            assert error is None, f"{split} line {number}: {list(error.path)}: {error.message}"
