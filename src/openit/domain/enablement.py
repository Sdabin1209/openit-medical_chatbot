"""Three-state evaluation of an item's enableWhen conditions."""

from collections.abc import Mapping
from typing import TypeGuard

from openit.domain.questionnaire import (
    EnableBehavior,
    EnableCondition,
    Enablement,
    Item,
    Operator,
    Questionnaire,
    SavedValue,
)


def enablement(
    item: Item, questionnaire: Questionnaire, saved: Mapping[str, SavedValue]
) -> Enablement:
    if not item.conditions:
        return Enablement.ENABLED
    states = [_condition_state(c, questionnaire, saved) for c in item.conditions]
    # Kleene three-valued logic, with PARENT_UNANSWERED as unknown: in ALL a definite
    # false (NOT_APPLICABLE) decides, in ANY a definite true (ENABLED) decides.
    if item.behavior is EnableBehavior.ALL:
        for blocking in (Enablement.NOT_APPLICABLE, Enablement.PARENT_UNANSWERED):
            if blocking in states:
                return blocking
        return Enablement.ENABLED
    for preferred in (Enablement.ENABLED, Enablement.PARENT_UNANSWERED):
        if preferred in states:
            return preferred
    return Enablement.NOT_APPLICABLE


def _condition_state(
    condition: EnableCondition,
    questionnaire: Questionnaire,
    saved: Mapping[str, SavedValue],
) -> Enablement:
    parent = questionnaire.item_of(condition.field_key)
    parent_state = enablement(parent, questionnaire, saved)
    if parent_state is not Enablement.ENABLED:
        return parent_state
    if condition.field_key not in saved:
        # R5: != holds when the field has no value; the others wait for one.
        if condition.operator is Operator.NE:
            return Enablement.ENABLED
        return Enablement.PARENT_UNANSWERED
    if _holds(condition, saved[condition.field_key]):
        return Enablement.ENABLED
    return Enablement.NOT_APPLICABLE


def _is_number(value: SavedValue) -> TypeGuard[int | float]:
    # bool is an int subclass but counts as a non-number.
    return isinstance(value, int | float) and not isinstance(value, bool)


def _equals(value: SavedValue, expected: SavedValue) -> bool:
    if _is_number(value) and _is_number(expected):
        return value == expected  # 3 == 3.0: integer and decimal compare by value
    return type(value) is type(expected) and value == expected


def _holds(condition: EnableCondition, value: SavedValue) -> bool:
    expected = condition.value
    if condition.operator is Operator.EQ:
        return _equals(value, expected)
    if condition.operator is Operator.NE:
        return not _equals(value, expected)
    if _is_number(value) and _is_number(expected):
        return value > expected
    return False
