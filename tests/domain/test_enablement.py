from collections.abc import Mapping

from openit.domain.enablement import enablement
from openit.domain.questionnaire import (
    EnableBehavior,
    EnableCondition,
    Enablement,
    Field,
    Item,
    Operator,
    Questionnaire,
    SavedValue,
    ValueKind,
)


def _item(
    item_id: str,
    field_key: str,
    conditions: tuple[EnableCondition, ...] = (),
    behavior: EnableBehavior = EnableBehavior.ALL,
    kind: ValueKind = ValueKind.BOOLEAN,
) -> Item:
    return Item(
        id=item_id,
        prefix="",
        text=item_id,
        section="s",
        fields=(Field(key=field_key, kind=kind, text=field_key),),
        conditions=conditions,
        behavior=behavior,
    )


def _questionnaire(*items: Item) -> Questionnaire:
    return Questionnaire(url="u", version="v", title="t", items=items)


def _eq(field_key: str, value: SavedValue = True) -> EnableCondition:
    return EnableCondition(field_key=field_key, operator=Operator.EQ, value=value)


def _gt(field_key: str, value: SavedValue = 0) -> EnableCondition:
    return EnableCondition(field_key=field_key, operator=Operator.GT, value=value)


def _ne(field_key: str, value: SavedValue = True) -> EnableCondition:
    return EnableCondition(field_key=field_key, operator=Operator.NE, value=value)


def _state(
    questionnaire: Questionnaire, item_id: str, saved: Mapping[str, SavedValue]
) -> Enablement:
    return enablement(questionnaire.item(item_id), questionnaire, saved)


def test_no_condition_is_enabled() -> None:
    q = _questionnaire(_item("A", "a"))
    assert _state(q, "A", {}) is Enablement.ENABLED


def test_eq_true_saved_true_enabled() -> None:
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_eq("a"),)))
    assert _state(q, "B", {"a": True}) is Enablement.ENABLED


def test_eq_true_saved_false_not_applicable() -> None:
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_eq("a"),)))
    assert _state(q, "B", {"a": False}) is Enablement.NOT_APPLICABLE


def test_missing_value_parent_unanswered() -> None:
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_eq("a"),)))
    assert _state(q, "B", {}) is Enablement.PARENT_UNANSWERED


def test_gt_zero() -> None:
    q = _questionnaire(_item("A", "days", kind=ValueKind.INTEGER), _item("B", "b", (_gt("days"),)))
    assert _state(q, "B", {"days": 0}) is Enablement.NOT_APPLICABLE
    assert _state(q, "B", {"days": 3}) is Enablement.ENABLED


def test_gt_with_non_number_is_not_applicable() -> None:
    q = _questionnaire(_item("A", "days", kind=ValueKind.INTEGER), _item("B", "b", (_gt("days"),)))
    assert _state(q, "B", {"days": "many"}) is Enablement.NOT_APPLICABLE
    assert _state(q, "B", {"days": True}) is Enablement.NOT_APPLICABLE


def test_inherits_parent_state() -> None:
    q = _questionnaire(
        _item("A", "x"),
        _item("B", "y", (_eq("x"),)),
        _item("C", "z", (_eq("y"),)),
    )
    # A.x false -> B not applicable -> C inherits even though B.y is true.
    assert _state(q, "C", {"x": False, "y": True}) is Enablement.NOT_APPLICABLE
    # A.x unanswered -> B parent unanswered -> C inherits it.
    assert _state(q, "C", {"y": True}) is Enablement.PARENT_UNANSWERED


def _three_way(behavior: EnableBehavior) -> tuple[Questionnaire, Item]:
    # p is the enabled-state source, n the not-applicable one, u the unanswered one.
    b = _item("B", "b", (_eq("p"), _eq("n"), _eq("u")), behavior)
    q = _questionnaire(_item("P", "p"), _item("N", "n"), _item("U", "u"), b)
    return q, b


def test_all_combination_order() -> None:
    # Kleene AND: a definite false decides, whatever is still unanswered.
    q, b = _three_way(EnableBehavior.ALL)
    assert enablement(b, q, {"p": True, "n": False}) is Enablement.NOT_APPLICABLE
    assert enablement(b, q, {"p": True, "n": True}) is Enablement.PARENT_UNANSWERED
    assert enablement(b, q, {"p": True, "n": False, "u": True}) is Enablement.NOT_APPLICABLE
    assert enablement(b, q, {"p": True, "n": True, "u": True}) is Enablement.ENABLED


def test_any_combination_order() -> None:
    q, b = _three_way(EnableBehavior.ANY)
    assert enablement(b, q, {"p": True, "n": False}) is Enablement.ENABLED
    assert enablement(b, q, {"p": False, "n": False}) is Enablement.PARENT_UNANSWERED
    assert enablement(b, q, {"p": False, "n": False, "u": False}) is Enablement.NOT_APPLICABLE


def test_eq_compares_int_and_float_numerically() -> None:
    # A decimal field compared with answerInteger 3 must match a saved 3.0.
    decimal = _item("A", "amount", kind=ValueKind.DECIMAL)
    q = _questionnaire(decimal, _item("B", "b", (_eq("amount", 3),)))
    assert _state(q, "B", {"amount": 3.0}) is Enablement.ENABLED
    assert _state(q, "B", {"amount": 3}) is Enablement.ENABLED
    assert _state(q, "B", {"amount": 3.5}) is Enablement.NOT_APPLICABLE
    q = _questionnaire(decimal, _item("B", "b", (_eq("amount", 2.0),)))
    assert _state(q, "B", {"amount": 2}) is Enablement.ENABLED


def test_eq_keeps_bool_apart_from_numbers() -> None:
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_eq("a", True),)))
    assert _state(q, "B", {"a": 1}) is Enablement.NOT_APPLICABLE
    q = _questionnaire(_item("A", "n", kind=ValueKind.INTEGER), _item("B", "b", (_eq("n", 1),)))
    assert _state(q, "B", {"n": True}) is Enablement.NOT_APPLICABLE


def test_ne_missing_value_is_enabled() -> None:
    # R5: a != condition holds when the field it names has no value.
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_ne("a"),)))
    assert _state(q, "B", {}) is Enablement.ENABLED


def test_ne_equal_value_not_applicable() -> None:
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_ne("a"),)))
    assert _state(q, "B", {"a": True}) is Enablement.NOT_APPLICABLE
    decimal = _item("A", "amount", kind=ValueKind.DECIMAL)
    q = _questionnaire(decimal, _item("B", "b", (_ne("amount", 3),)))
    assert _state(q, "B", {"amount": 3.0}) is Enablement.NOT_APPLICABLE


def test_ne_different_value_enabled() -> None:
    q = _questionnaire(_item("A", "a"), _item("B", "b", (_ne("a"),)))
    assert _state(q, "B", {"a": False}) is Enablement.ENABLED
    # bool and numbers stay apart, as with =.
    assert _state(q, "B", {"a": 1}) is Enablement.ENABLED


def test_ne_inherits_parent_state() -> None:
    q = _questionnaire(
        _item("A", "x"),
        _item("B", "y", (_eq("x"),)),
        _item("C", "z", (_ne("y"),)),
    )
    # The parent rule comes first: B not applicable or unanswered passes to C.
    assert _state(q, "C", {"x": False}) is Enablement.NOT_APPLICABLE
    assert _state(q, "C", {}) is Enablement.PARENT_UNANSWERED
