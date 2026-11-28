from openit.domain.migration import migrate_state
from openit.domain.types import (
    END_ITEM,
    EnableCondition,
    Field,
    Item,
    Operator,
    PendingReask,
    Questionnaire,
    SessionState,
    SessionStatus,
    ValueKind,
)

CLOSING = "closing sentence"


def _item(item_id: str, *keys: str, requires: str | None = None) -> Item:
    conditions = (
        (EnableCondition(field_key=requires, operator=Operator.EQ, value=True),) if requires else ()
    )
    return Item(
        id=item_id,
        prefix="",
        text=item_id,
        section="s",
        fields=tuple(Field(key=key, kind=ValueKind.BOOLEAN, text=key) for key in keys),
        conditions=conditions,
    )


def _questionnaire(*items: Item, version: str = "2") -> Questionnaire:
    return Questionnaire(url="u", version=version, title="t", items=items)


def _state(current_item: str | None, **update: object) -> SessionState:
    base = SessionState(questionnaire_url="u", questionnaire_version="1", current_item=current_item)
    return base.model_copy(update=update)


def _pending(item_id: str) -> PendingReask:
    return PendingReask(item_id=item_id, fields={"a.x": "UNCLEAR"}, ask="ask")


def test_before_first_turn_changes_version_only() -> None:
    new = _questionnaire(_item("A", "a.x"))
    state = _state(None, saved={"a.x": True}, failure_streak=1)
    assert migrate_state(state, new, CLOSING) == state.model_copy(
        update={"questionnaire_version": "2"}
    )


def test_current_item_kept_when_still_enabled() -> None:
    new = _questionnaire(_item("A", "a.x"), _item("B", "b.x"))
    state = _state(
        "B",
        closed=frozenset({"A"}),
        saved={"a.x": True},
        reask_item="B",
        reask_count=1,
        pending=_pending("B"),
        last_reply="said",
    )
    migrated = migrate_state(state, new, CLOSING)
    assert migrated == state.model_copy(update={"questionnaire_version": "2"})


def test_removed_current_item_clears_reask_and_picks_first_open() -> None:
    new = _questionnaire(_item("A", "a.x"), _item("C", "c.x"))
    state = _state(
        "B",
        closed=frozenset({"A"}),
        reask_item="B",
        reask_count=2,
        pending=_pending("B"),
        failure_streak=1,
        last_reply="said",
    )
    migrated = migrate_state(state, new, CLOSING)
    assert migrated.current_item == "C"
    assert migrated.pending is None
    assert migrated.reask_item is None
    assert migrated.reask_count == 0
    assert migrated.questionnaire_version == "2"
    assert migrated.last_reply == "said"
    assert migrated.failure_streak == 1
    assert migrated.status is SessionStatus.ACTIVE


def test_disabled_current_item_is_replaced() -> None:
    new = _questionnaire(_item("A", "a.x"), _item("B", "b.x", requires="a.x"), _item("C", "c.x"))
    state = _state(
        "B", saved={"a.x": False}, closed=frozenset({"A"}), pending=_pending("B"), reask_item="B"
    )
    migrated = migrate_state(state, new, CLOSING)
    assert migrated.current_item == "C"
    assert migrated.pending is None
    assert migrated.reask_item is None


def test_filled_items_closed_before_picking() -> None:
    new = _questionnaire(_item("A", "a.x"), _item("N", "n.x"), _item("C", "c.x"))
    # N is new but its field was already saved, so it counts as done.
    state = _state("B", saved={"a.x": True, "n.x": True}, closed=frozenset({"A"}))
    migrated = migrate_state(state, new, CLOSING)
    assert migrated.closed == {"A", "N"}
    assert migrated.current_item == "C"


def test_end_after_migration_ends_with_closing() -> None:
    new = _questionnaire(_item("A", "a.x"))
    state = _state("B", saved={"a.x": True}, closed=frozenset({"A"}), last_reply="said")
    migrated = migrate_state(state, new, CLOSING)
    assert migrated.current_item == END_ITEM
    assert migrated.last_reply == CLOSING
    assert migrated.status is SessionStatus.ENDED


def test_current_item_end_on_active_session_is_recomputed() -> None:
    new = _questionnaire(_item("A", "a.x"))
    migrated = migrate_state(_state(END_ITEM), new, CLOSING)
    assert migrated.current_item == "A"
    assert migrated.status is SessionStatus.ACTIVE


def test_values_of_removed_fields_are_kept() -> None:
    new = _questionnaire(_item("A", "a.x"), _item("C", "c.x"))
    state = _state(
        "B",
        saved={"b.gone": True, "a.x": False},
        blank_reasons={"b.blank": "NONE"},
        closed=frozenset({"A", "B"}),
    )
    migrated = migrate_state(state, new, CLOSING)
    assert migrated.saved == {"b.gone": True, "a.x": False}
    assert migrated.blank_reasons == {"b.blank": "NONE"}
    assert migrated.closed >= {"A", "B"}
