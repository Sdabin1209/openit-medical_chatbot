"""Three-state evaluation of an item's enableWhen conditions."""

from collections.abc import Mapping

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
    if item.behavior is EnableBehavior.ALL:
        for blocking in (Enablement.PARENT_UNANSWERED, Enablement.NOT_APPLICABLE):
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
        return Enablement.PARENT_UNANSWERED
    if _holds(condition, saved[condition.field_key]):
        return Enablement.ENABLED
    return Enablement.NOT_APPLICABLE


def _holds(condition: EnableCondition, value: SavedValue) -> bool:
    if condition.operator is Operator.EQ:
        return type(value) is type(condition.value) and value == condition.value
    # bool is an int subclass but counts as a non-number.
    if isinstance(value, bool) or isinstance(condition.value, bool):
        return False
    if isinstance(value, int | float) and isinstance(condition.value, int | float):
        return value > condition.value
    return False
