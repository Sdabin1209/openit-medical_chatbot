from typing import TypedDict

import pytest

from openit.domain.turn.interpreter_input import (
    InterpreterInputIn,
    build_a_input,
    interpreter_input_node,
)
from openit.domain.types import (
    AInput,
    PendingReask,
    Questionnaire,
    SavedValue,
    SessionState,
    StateEntry,
)
from tests.domain.turn.fakes import load_mini, load_national, make_ports, run_node

MINI = load_mini().questionnaire
NATIONAL = load_national().questionnaire


def _session(
    questionnaire: Questionnaire,
    current_item: str,
    saved: dict[str, SavedValue] | None = None,
    pending: PendingReask | None = None,
) -> SessionState:
    return SessionState(
        questionnaire_url=questionnaire.url,
        questionnaire_version=questionnaire.version,
        saved=saved or {},
        current_item=current_item,
        last_reply="counselor said this",
        pending=pending,
    )


def _answered(value: SavedValue) -> StateEntry:
    return StateEntry(status="ANSWERED", value=value)


def test_a_input_shape_has_four_keys() -> None:
    a_input = build_a_input(_session(MINI, "Q4"), "patient said this", MINI)
    assert set(a_input.model_dump()) == {
        "question_id",
        "current_question",
        "user_utterance",
        "state",
    }
    assert a_input.question_id == "Q4"
    assert a_input.current_question == "counselor said this"
    assert a_input.user_utterance == "patient said this"
    assert a_input.state == {}


def test_state_includes_current_previous_and_reference_items() -> None:
    # Q5 refers to Q4; with Q4 = yes, the item just before Q5 that applies is Q4_1.
    # The mini fixture's one reference (Q4_1 -> Q4) is also its previous item, so it
    # cannot tell the two rules apart; the real questionnaire can.
    saved: dict[str, SavedValue] = {
        "Q3.answer": "no",
        "Q4.answer": True,
        "Q4_1.status": "current",
        "Q4_1.total_years": 10,
        "Q5.answer": False,
        "Q6.answer": True,
    }
    a_input = build_a_input(_session(NATIONAL, "Q5", saved), "u", NATIONAL)
    assert a_input.state == {
        "Q4.answer": _answered(True),
        "Q4_1.status": _answered("current"),
        "Q4_1.total_years": _answered(10),
        "Q5.answer": _answered(False),
    }


@pytest.mark.parametrize(
    ("saved", "expected"),
    [
        # Q4 = no: Q4_1 does not apply, so a stale Q4_1 value stays out.
        (
            {"Q4.answer": False, "Q4_1.years": 3, "Q7_1.amount": 2.0},
            {"Q4.answer": _answered(False), "Q7_1.amount": _answered(2.0)},
        ),
        # Q4 unanswered: Q4_1 waits on its parent, so it is skipped too.
        (
            {"Q4_1.years": 3, "Q7_1.amount": 2.0},
            {"Q7_1.amount": _answered(2.0)},
        ),
    ],
    ids=["not_applicable", "parent_unanswered"],
)
def test_previous_item_skips_not_enabled_items(
    saved: dict[str, SavedValue], expected: dict[str, StateEntry]
) -> None:
    a_input = build_a_input(_session(MINI, "Q7_1", saved), "u", MINI)
    assert a_input.state == expected


def test_state_includes_pending_fields_with_status_and_null() -> None:
    pending = PendingReask(
        item_id="Q4_1",
        fields={"Q4_1.years": "MISSING", "Q4_1.period": "UNCLEAR"},
        ask="ask phrase",
    )
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, pending)
    a_input = build_a_input(session, "u", MINI)
    assert a_input.state == {
        "Q4.answer": _answered(True),
        "Q4_1.years": StateEntry(status="MISSING", value=None),
        "Q4_1.period": StateEntry(status="UNCLEAR", value=None),
    }


def test_state_excludes_pending_fields_already_saved() -> None:
    pending = PendingReask(
        item_id="Q4_1",
        fields={"Q4_1.years": "MISSING", "Q4_1.period": "UNCLEAR"},
        ask="ask phrase",
    )
    session = _session(MINI, "Q4_1", {"Q4.answer": True, "Q4_1.years": 10}, pending)
    a_input = build_a_input(session, "u", MINI)
    assert a_input.state == {
        "Q4.answer": _answered(True),
        "Q4_1.years": _answered(10),
        "Q4_1.period": StateEntry(status="UNCLEAR", value=None),
    }


def test_pending_of_another_item_is_left_out() -> None:
    pending = PendingReask(item_id="Q4_1", fields={"Q4_1.years": "MISSING"}, ask="ask phrase")
    session = _session(MINI, "Q7_1", {"Q4.answer": True}, pending)
    assert build_a_input(session, "u", MINI).state == {}


def test_first_item_has_no_previous_item() -> None:
    session = _session(MINI, "Q4", {"Q4.answer": True, "Q4_1.years": 3})
    assert build_a_input(session, "u", MINI).state == {"Q4.answer": _answered(True)}


@pytest.mark.parametrize("missing", ["current_item", "last_reply"])
def test_needs_a_current_item_and_last_reply(missing: str) -> None:
    session = _session(MINI, "Q4").model_copy(update={missing: None})
    with pytest.raises(ValueError, match=missing):
        build_a_input(session, "u", MINI)


class _State(TypedDict, total=False):
    session: SessionState
    utterance: str
    a_input: AInput
    unrelated: str


@pytest.mark.asyncio
async def test_node_writes_only_the_a_input() -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True})
    final, events = await run_node(
        _State,
        interpreter_input_node,
        InterpreterInputIn,
        {"session": session, "utterance": "u", "unrelated": "kept"},
        make_ports(load_mini()),
    )
    assert final == {
        "session": session,
        "utterance": "u",
        "unrelated": "kept",
        "a_input": build_a_input(session, "u", MINI),
    }
    assert events == []
