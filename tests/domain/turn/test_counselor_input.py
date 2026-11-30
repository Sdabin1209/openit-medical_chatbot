from collections.abc import Sequence
from typing import TypedDict

import pytest

from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.ports import PhraseRenderError
from openit.domain.progress import values_to_save
from openit.domain.turn.counselor_input import (
    REVISIT_REASON,
    CounselorInputIn,
    build_b_input,
    build_revisit_input,
    build_start_input,
    counselor_input_node,
)
from openit.domain.types import (
    END_ITEM,
    Action,
    AOutput,
    PendingReask,
    SavedValue,
    SessionState,
    ValueOut,
)
from tests.domain.turn.fakes import (
    a_output,
    a_value,
    load_mini,
    load_national,
    make_ports,
    make_session,
    run_node,
)

LOADED = load_mini()
MINI = LOADED.questionnaire
BOOK = DataPhraseBook(LOADED)
UTTERANCE = "patient said this"

YEARS = "Q4_1.years"
SOJU = "Q7_1[soju].amount"


def _build(
    output: AOutput,
    session: SessionState | None = None,
    next_item: str = "Q4_1",
    *,
    limit_skip: bool = False,
    skipped_item: str | None = None,
) -> tuple[dict[str, object], PendingReask | None]:
    turn_start = session or make_session(
        MINI, "Q4_1", {"Q4.answer": True}, closed=frozenset({"Q4"})
    )
    return build_b_input(
        turn_start,
        output,
        values_to_save(output),
        next_item,
        limit_skip,
        skipped_item,
        UTTERANCE,
        BOOK,
        MINI,
    )


def _keys(*extra: str) -> set[str]:
    return {"action", "known", "next", "topic", "user_utterance", *extra}


_HOLD_KEYS = {"action", "hold", "known", "next", "reason", "topic", "user_utterance"}


@pytest.mark.parametrize(
    ("output", "next_item", "limit_skip", "keys"),
    [
        (a_output(Action.NEXT, a_value(YEARS, 10)), "Q7_1", False, _keys()),
        (a_output(Action.CORRECT, a_value(YEARS, 12)), "Q7_1", False, _keys()),
        (
            a_output(Action.REASK, targets=(YEARS,), reason="MISSING"),
            "Q4_1",
            False,
            _keys("ask", "reason"),
        ),
        (
            a_output(
                Action.CONFIRM,
                a_value(YEARS, 20, save=False, status="CONFLICT"),
                targets=(YEARS,),
                reason="CONFLICT_WITH_PREVIOUS",
            ),
            "Q4_1",
            False,
            _keys("ask", "previous", "current", "reason"),
        ),
        (a_output(Action.HOLD, targets=(YEARS,), reason="UNCERTAIN"), "Q7_1", False, _HOLD_KEYS),
        (a_output(Action.SKIP, targets=(YEARS,), reason="REFUSED"), "Q7_1", False, _HOLD_KEYS),
        (a_output(Action.REDIRECT, reason="OFF_TOPIC"), "Q4_1", False, _keys("reason")),
        (
            a_output(Action.REASK, targets=(YEARS,), reason="MISSING"),
            "Q7_1",
            True,
            _HOLD_KEYS,
        ),
    ],
    ids=["NEXT", "CORRECT", "REASK", "CONFIRM", "HOLD", "SKIP", "REDIRECT", "limit_skip"],
)
def test_keys_follow_the_training_shape(
    output: AOutput, next_item: str, limit_skip: bool, keys: set[str]
) -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True, YEARS: 10}, closed=frozenset({"Q4"}))
    b_input, _ = _build(
        output,
        session,
        next_item,
        limit_skip=limit_skip,
        skipped_item="Q4_1" if limit_skip else None,
    )
    assert set(b_input) == keys
    assert b_input["action"] == ("SKIP" if limit_skip else output.action.value)
    assert b_input["user_utterance"] == UTTERANCE


def test_start_input_has_the_start_shape() -> None:
    assert build_start_input("Q4", BOOK) == {
        "action": "START",
        "topic": BOOK.topic("Q4"),
        "next": {"question_id": "Q4", "text": BOOK.question("Q4"), "type": "NEXT"},
    }


def test_next_contents_come_from_the_phrase_book_and_a() -> None:
    output = a_output(
        Action.NEXT,
        a_value(YEARS, 10),
        a_value("Q4_1.period", "long"),
        a_value(SOJU, 2, save=False),
    )
    b_input, pending = _build(output, next_item="Q7_1")
    assert b_input == {
        "action": "NEXT",
        "known": BOOK.known(
            [
                ValueOut(key=YEARS, value=10, approximate=False),
                ValueOut(key="Q4_1.period", value="long", approximate=False),
            ]
        ),
        "next": {"question_id": "Q7_1", "text": BOOK.question("Q7_1"), "type": "NEXT"},
        "topic": BOOK.topic("Q4_1"),
        "user_utterance": UTTERANCE,
    }
    assert pending is None


def test_approximate_precision_reaches_the_phrase_book() -> None:
    value = a_value(YEARS, 20).model_copy(update={"precision": "approximate"})
    b_input, _ = _build(a_output(Action.NEXT, value), next_item="Q7_1")
    assert b_input["known"] == BOOK.known([ValueOut(key=YEARS, value=20, approximate=True)])


def test_reask_builds_ask_and_a_new_pending() -> None:
    output = a_output(
        Action.REASK,
        a_value("Q4_1.period", None, save=False, status="UNCLEAR"),
        targets=(YEARS, "Q4_1.period"),
        reason="VAGUE_QUANTITY",
    )
    b_input, pending = _build(output)
    ask = BOOK.ask("VAGUE_QUANTITY", (YEARS, "Q4_1.period"))
    assert b_input["ask"] == ask
    assert b_input["reason"] == "VAGUE_QUANTITY"
    # Only the status A gave goes into the pending re-ask (design 10.2).
    assert pending == PendingReask(item_id="Q4_1", fields={"Q4_1.period": "UNCLEAR"}, ask=ask)


def test_pending_fields_only_from_a_values() -> None:
    # A target without an AValue is absent; an AValue that is not a target is too.
    output = a_output(
        Action.REASK,
        a_value(YEARS, None, save=False, status="UNCLEAR"),
        a_value("Q4.answer", True),
        targets=(YEARS, "Q4_1.period"),
        reason="MISSING",
    )
    _, pending = _build(output)
    assert pending is not None
    assert pending.fields == {YEARS: "UNCLEAR"}
    _, pending = _build(a_output(Action.REASK, targets=(YEARS,), reason="MISSING"))
    assert pending is not None
    assert pending.fields == {}


class _NoKnownBook(DataPhraseBook):
    """The real phrase book, except that rendering `known` fails."""

    def known(self, values: Sequence[ValueOut]) -> str:
        raise PhraseRenderError("known must not be rendered here")


def test_confirm_does_not_render_known() -> None:
    # CONFIRM and a limit skip send known="", so known is never rendered for them.
    book = _NoKnownBook(LOADED)
    session = make_session(MINI, "Q4_1", {"Q4.answer": True, YEARS: 10}, closed=frozenset({"Q4"}))
    output = a_output(
        Action.CONFIRM,
        a_value("Q4_1.period", "long"),
        a_value(YEARS, 20, save=False, status="CONFLICT"),
        targets=(YEARS,),
        reason="CONFLICT_WITH_PREVIOUS",
    )
    for limit_skip, next_item in ((False, "Q4_1"), (True, "Q7_1")):
        b_input, _ = build_b_input(
            session,
            output,
            values_to_save(output),
            next_item,
            limit_skip,
            "Q4_1" if limit_skip else None,
            UTTERANCE,
            book,
            MINI,
        )
        assert b_input["known"] == ""


def test_confirm_builds_previous_and_current_and_a_new_pending() -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True, YEARS: 10}, closed=frozenset({"Q4"}))
    conflict = a_value(YEARS, 20, save=False, status="CONFLICT")
    output = a_output(Action.CONFIRM, conflict, targets=(YEARS,), reason="CONFLICT_WITH_PREVIOUS")
    b_input, pending = _build(output, session)
    ask = BOOK.ask("CONFLICT_WITH_PREVIOUS", (YEARS,))
    previous = BOOK.previous("CONFLICT_WITH_PREVIOUS", (YEARS,), session.saved)
    current = BOOK.current((YEARS,), [ValueOut(key=YEARS, value=20, approximate=False)])
    assert (b_input["ask"], b_input["previous"], b_input["current"]) == (ask, previous, current)
    assert pending == PendingReask(
        item_id="Q4_1",
        fields={YEARS: "CONFLICT"},
        ask=ask,
        previous=previous,
        current=current,
    )


def test_end_next_has_type_only() -> None:
    b_input, _ = _build(a_output(Action.NEXT, a_value(YEARS, 10)), next_item=END_ITEM)
    assert b_input["next"] == {"type": "END"}


@pytest.mark.parametrize(
    ("output", "limit_skip", "next_type"),
    [
        (a_output(Action.REASK, targets=(YEARS,), reason="MISSING"), False, "SAME"),
        (a_output(Action.CONFIRM, targets=(YEARS,), reason="CONFLICT"), False, "SAME"),
        (a_output(Action.REDIRECT, reason="ASK_MEANING"), False, "SAME"),
        (a_output(Action.NEXT, a_value(YEARS, 10)), False, "NEXT"),
        (a_output(Action.REASK, targets=(YEARS,), reason="MISSING"), True, "NEXT"),
    ],
    ids=["REASK", "CONFIRM", "REDIRECT", "NEXT", "limit_skip"],
)
def test_same_type_for_reask_confirm_redirect(
    output: AOutput, limit_skip: bool, next_type: str
) -> None:
    b_input, _ = _build(output, limit_skip=limit_skip, skipped_item="Q4_1" if limit_skip else None)
    assert b_input["next"] == {
        "question_id": "Q4_1",
        "text": BOOK.question("Q4_1"),
        "type": next_type,
    }


def test_confirm_and_limit_known_is_empty() -> None:
    # Design 10.4: both carry no saved value in `known`, even with a value saved this turn.
    saved_too = a_value("Q4_1.period", "long")
    confirm = a_output(
        Action.CONFIRM,
        saved_too,
        a_value(YEARS, 20, save=False, status="CONFLICT"),
        targets=(YEARS,),
        reason="CONFLICT_WITH_PREVIOUS",
    )
    assert _build(confirm)[0]["known"] == ""
    reask = a_output(Action.REASK, saved_too, targets=(YEARS,), reason="MISSING")
    limit, pending = _build(reask, next_item="Q7_1", limit_skip=True, skipped_item="Q4_1")
    assert (limit["known"], limit["reason"], pending) == ("", "LIMIT_REACHED", None)
    # A plain REASK does carry the value it saved.
    expected = BOOK.known([ValueOut(key="Q4_1.period", value="long", approximate=False)])
    assert _build(reask)[0]["known"] == expected


def test_hold_is_the_label_of_the_item() -> None:
    hold, pending = _build(
        a_output(Action.HOLD, targets=(YEARS,), reason="UNCERTAIN"), next_item="Q7_1"
    )
    assert (hold["hold"], hold["known"], hold["reason"]) == (BOOK.label("Q4_1"), "", "UNCERTAIN")
    assert pending is None
    session = make_session(MINI, "Q7_2", {SOJU: 2}, closed=frozenset({"Q4", "Q7_1"}))
    output = a_output(Action.CONFIRM, targets=("Q7_2[soju].amount",), reason="CONFLICT")
    limit, _ = _build(output, session, "Q4_1", limit_skip=True, skipped_item="Q7_2")
    assert (limit["hold"], limit["topic"]) == (BOOK.label("Q7_2"), BOOK.topic("Q7_2"))


def test_redirect_carries_pending_of_same_item() -> None:
    pending = PendingReask(
        item_id="Q4_1", fields={YEARS: "CONFLICT"}, ask="ask then", previous="was", current="is"
    )
    session = make_session(MINI, "Q4_1", {"Q4.answer": True, YEARS: 10}, pending=pending)
    b_input, kept = _build(a_output(Action.REDIRECT, reason="ASK_MEANING"), session)
    assert (b_input["ask"], b_input["previous"], b_input["current"]) == ("ask then", "was", "is")
    assert kept == pending
    # A REASK's pending has no previous or current, and B gets only its ask.
    reask_pending = PendingReask(item_id="Q4_1", fields={YEARS: "MISSING"}, ask="ask then")
    session = make_session(MINI, "Q4_1", {"Q4.answer": True}, pending=reask_pending)
    b_input, kept = _build(a_output(Action.REDIRECT, reason="OFF_TOPIC"), session)
    assert set(b_input) == _keys("reason", "ask")
    assert kept == reask_pending


@pytest.mark.parametrize(
    "pending",
    [None, PendingReask(item_id="Q7_2", fields={"Q7_2[soju].amount": "MISSING"}, ask="other")],
    ids=["no_pending", "pending_of_another_item"],
)
def test_redirect_without_pending_has_no_ask(pending: PendingReask | None) -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True}, pending=pending)
    b_input, kept = _build(a_output(Action.REDIRECT, reason="OFF_TOPIC"), session)
    assert set(b_input) == _keys("reason")
    # REDIRECT leaves the pending re-ask as it was (design 6.3).
    assert kept == pending


def test_note_copied_only_when_present() -> None:
    with_note = a_output(Action.REDIRECT, reason="OUT_OF_SCHEMA").model_copy(
        update={"note": "note from A"}
    )
    assert _build(with_note)[0]["note"] == "note from A"
    assert "note" not in _build(a_output(Action.REDIRECT, reason="OUT_OF_SCHEMA"))[0]
    # Only the REDIRECT shape has a note (design 6.6).
    next_with_note = a_output(Action.NEXT, a_value(YEARS, 10)).model_copy(
        update={"note": "note from A"}
    )
    assert "note" not in _build(next_with_note, next_item="Q7_1")[0]


@pytest.mark.parametrize(
    "action", [Action.REASK, Action.CONFIRM, Action.HOLD, Action.SKIP, Action.REDIRECT]
)
def test_missing_reason_becomes_empty_string(action: Action) -> None:
    targets = None if action is Action.REDIRECT else (YEARS,)
    b_input, _ = _build(a_output(action, targets=targets, reason=None))
    assert b_input["reason"] == ""


@pytest.mark.parametrize(
    ("output", "topic_item"),
    [
        (
            a_output(Action.CONFIRM, a_value(YEARS, 10), targets=(SOJU,), reason="CONFLICT"),
            "Q7_1",
        ),
        (a_output(Action.NEXT, a_value(SOJU, 9, save=False), a_value(YEARS, 10)), "Q4_1"),
        (a_output(Action.REDIRECT, a_value(YEARS, None), reason="OFF_TOPIC"), "Q7_2"),
    ],
    ids=["first_target", "first_saved_value", "turn_start_item"],
)
def test_topic_rule_targets_then_values_then_turn_start_item(
    output: AOutput, topic_item: str
) -> None:
    session = make_session(MINI, "Q7_2", {"Q4.answer": True})
    b_input, _ = _build(output, session, "Q7_2")
    assert b_input["topic"] == BOOK.topic(topic_item)


@pytest.mark.parametrize(
    ("output", "next_item"),
    [
        (a_output(Action.REASK, targets=("Q4_1.unknown",), reason="MISSING"), "Q4_1"),
        (a_output(Action.NEXT, a_value(YEARS, 10)), "Q99"),
    ],
    ids=["unknown_target", "unknown_next_item"],
)
def test_unknown_field_raises_phrase_render_error(output: AOutput, next_item: str) -> None:
    with pytest.raises(PhraseRenderError):
        _build(output, next_item=next_item)


class _State(TypedDict, total=False):
    session: SessionState
    utterance: str | None
    updated_session: SessionState
    a_output: AOutput
    reask_item: str | None
    limit_skip: bool
    next_item_id: str
    revisit_item: str
    b_input: dict[str, object] | None
    reply: str | None
    unrelated: str


@pytest.mark.asyncio
async def test_start_node_writes_start_input_and_first_item() -> None:
    session = SessionState(questionnaire_url=MINI.url, questionnaire_version=MINI.version)
    final, events = await run_node(
        _State,
        counselor_input_node,
        CounselorInputIn,
        {"session": session, "unrelated": "kept"},
        make_ports(LOADED),
    )
    assert final == {
        "session": session,
        "unrelated": "kept",
        "updated_session": session.model_copy(update={"current_item": "Q4"}),
        "b_input": build_start_input("Q4", BOOK),
    }
    assert events == []


@pytest.mark.asyncio
async def test_node_writes_b_input_and_pending_into_the_session() -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True}, closed=frozenset({"Q4"}))
    updated = session.model_copy(update={"reask_item": "Q4_1", "reask_count": 1})
    output = a_output(Action.REASK, targets=(YEARS,), reason="MISSING")
    final, events = await run_node(
        _State,
        counselor_input_node,
        CounselorInputIn,
        {
            "session": session,
            "utterance": UTTERANCE,
            "updated_session": updated,
            "a_output": output,
            "reask_item": "Q4_1",
            "limit_skip": False,
            "next_item_id": "Q4_1",
            "unrelated": "kept",
        },
        make_ports(LOADED),
    )
    b_input, pending = _build(output, session)
    assert final["b_input"] == b_input
    assert final["updated_session"] == updated.model_copy(update={"pending": pending})
    assert "reply" not in final
    assert final["unrelated"] == "kept"
    assert events == []


@pytest.mark.asyncio
async def test_limit_then_end_uses_closing_and_no_b_input() -> None:
    pending = PendingReask(item_id="Q7_2", fields={"Q7_2[soju].amount": "MISSING"}, ask="ask")
    session = make_session(
        MINI, "Q7_2", {"Q4.answer": False}, closed=frozenset({"Q4", "Q7_1"}), pending=pending
    )
    updated = session.model_copy(update={"closed": session.closed | {"Q7_2"}})
    output = a_output(Action.REASK, targets=("Q7_2[soju].amount",), reason="MISSING")
    final, _ = await run_node(
        _State,
        counselor_input_node,
        CounselorInputIn,
        {
            "session": session,
            "utterance": UTTERANCE,
            "updated_session": updated,
            "a_output": output,
            "reask_item": "Q7_2",
            "limit_skip": True,
            "next_item_id": END_ITEM,
        },
        make_ports(LOADED),
    )
    assert final["b_input"] is None
    assert final["reply"] == BOOK.closing()
    assert final["updated_session"] == updated.model_copy(update={"pending": None})


# --- a revisit (Q97; revisit spec "설계 확인 뒤 정한 것" 1) ------------------------------

NATIONAL_LOADED = load_national()
NATIONAL = NATIONAL_LOADED.questionnaire
NATIONAL_BOOK = DataPhraseBook(NATIONAL_LOADED)
# The keys of every trained REASK input (9,991 rows of lora_b_train).
REASK_KEYS = {"action", "ask", "known", "next", "reason", "topic", "user_utterance"}


def test_revisit_input_is_the_trained_reask_shape_from_data_phrases() -> None:
    saved = {"Q1.D03.diagnosed": True, "Q1.D03.on_medication": False, "Q4.answer": True}
    b_input = build_revisit_input("Q1.D03", saved, NATIONAL_BOOK, NATIONAL)

    assert set(b_input) == REASK_KEYS
    assert REVISIT_REASON == "MISSING"
    assert b_input == {
        "action": "REASK",
        "ask": NATIONAL_BOOK.topic("Q1.D03"),
        "known": NATIONAL_BOOK.known(
            [
                ValueOut(key="Q1.D03.diagnosed", value=True, approximate=False),
                ValueOut(key="Q1.D03.on_medication", value=False, approximate=False),
            ]
        ),
        "next": {
            "question_id": "Q1.D03",
            "text": NATIONAL_BOOK.question("Q1.D03"),
            "type": "SAME",
        },
        "reason": "MISSING",
        "topic": NATIONAL_BOOK.topic("Q1.D03"),
        "user_utterance": NATIONAL_BOOK.revisit_utterance("Q1.D03"),
    }


def test_revisit_known_takes_the_items_saved_values_in_field_order() -> None:
    # Saved out of field order and beside another item's value: only Q4_1's, in its order.
    saved: dict[str, SavedValue] = {
        "Q4_1.years_since_quit": 2,
        "Q4.answer": True,
        "Q4_1.status": "former",
    }
    b_input = build_revisit_input("Q4_1", saved, NATIONAL_BOOK, NATIONAL)

    assert b_input["known"] == NATIONAL_BOOK.known(
        [
            ValueOut(key="Q4_1.status", value="former", approximate=False),
            ValueOut(key="Q4_1.years_since_quit", value=2, approximate=False),
        ]
    )


def test_revisit_known_is_empty_for_an_item_without_saved_values() -> None:
    """A held or skipped item: trained REASK rows have an empty `known` (8,533 of 9,991,
    1,888 of them MISSING), so no blank-reason phrase is needed (spec item 1)."""
    b_input = build_revisit_input("Q3", {"Q4.answer": True}, NATIONAL_BOOK, NATIONAL)
    assert b_input["known"] == ""


def test_revisit_input_needs_the_items_phrases() -> None:
    with pytest.raises(PhraseRenderError):
        build_revisit_input("Q4", {}, _NoRevisitBook(LOADED), MINI)


class _NoRevisitBook(DataPhraseBook):
    def revisit_utterance(self, item_id: str) -> str:
        raise PhraseRenderError(item_id)


@pytest.mark.asyncio
async def test_revisit_node_writes_the_revisit_input_and_keeps_the_reopened_session() -> None:
    start = make_session(
        MINI, "Q7_1", {"Q4.answer": True, "Q4_1.years": 10}, closed=frozenset({"Q4", "Q4_1"})
    )
    reopened = start.model_copy(update={"closed": frozenset({"Q4"}), "current_item": "Q4_1"})
    final, events = await run_node(
        _State,
        counselor_input_node,
        CounselorInputIn,
        {"session": start, "updated_session": reopened, "revisit_item": "Q4_1"},
        make_ports(LOADED),
    )

    assert final["b_input"] == build_revisit_input("Q4_1", reopened.saved, BOOK, MINI)
    assert final["updated_session"] == reopened
    assert "reply" not in final
    assert events == []
