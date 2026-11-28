"""JSON schema for model A's output, built from the questionnaire's allowed lists.

vLLM's structured output enforces this schema. It holds only the questionnaire's
allowed lists (item IDs plus END, field keys, per-field value kinds and choice
codes) and the action enum; no rule ties one field to another (requirements §5).
Property order is alphabetical because vLLM generates keys in schema order and
the training outputs are alphabetical.
"""

from typing import Any

from openit.domain.types import END_ITEM, Action, Field, Questionnaire, ValueKind

_STRING: dict[str, Any] = {"type": "string"}
_KIND_SCHEMAS: dict[ValueKind, dict[str, Any]] = {
    ValueKind.BOOLEAN: {"type": "boolean"},
    ValueKind.INTEGER: {"type": "integer"},
    ValueKind.DECIMAL: {"type": "number"},
}


def _kind_schema(field: Field) -> dict[str, Any]:
    if field.kind is ValueKind.CHOICE:
        return {"enum": [choice.code for choice in field.choices]}
    return dict(_KIND_SCHEMAS[field.kind])


def _value_branch(field: Field) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "key": {"const": field.key},
            "precision": dict(_STRING),
            "save": {"type": "boolean"},
            "status": dict(_STRING),
            "value": {"anyOf": [_kind_schema(field), {"type": "null"}]},
        },
        "required": ["key", "precision", "save", "status", "value"],
        "additionalProperties": False,
    }


def build_a_schema(questionnaire: Questionnaire) -> dict[str, Any]:
    fields = [field for item in questionnaire.items for field in item.fields]
    return {
        "type": "object",
        "properties": {
            "action": {"enum": [action.value for action in Action]},
            "next_item": {"enum": [item.id for item in questionnaire.items] + [END_ITEM]},
            "note": dict(_STRING),
            "reason": dict(_STRING),
            "targets": {"type": "array", "items": {"enum": [field.key for field in fields]}},
            "values": {
                "type": "array",
                "items": {"anyOf": [_value_branch(field) for field in fields]},
            },
        },
        "required": ["action", "next_item", "values"],
        "additionalProperties": False,
    }
