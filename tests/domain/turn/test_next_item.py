from typing import TypedDict

import pytest

from openit.domain.turn.apply_values import apply_values
from openit.domain.turn.count_reasks import count_reasks
from openit.domain.turn.next_item import END_ITEM, NextItemIn, choose_next_item, next_item_node
from openit.domain.types import (
    Action,
    AOutput,
    Questionnaire,
    SavedValue,
    SessionState,
    SessionStatus,
)
from tests.domain.turn.fakes import (
    a_output,
    a_value,
    load_mini,
    load_national,
    make_ports,
    run_node,
)

MINI = load_mini().questionnaire
NATIONAL = load_national().questionnaire


def _session(
    questionnaire: Questionnaire,
    current_item: str,
    saved: dict[str, SavedValue] | None = None,
    closed: frozenset[str] = frozenset(),
) -> SessionState:
    return SessionState(
        questionnaire_url=questionnaire.url,
        questionnaire_version=questionnaire.version,
        saved=saved or {},
        closed=closed,
        current_item=current_item,
        last_reply="counselor said this",
    )


def _turn(
    state: SessionState, output: AOutput, questionnaire: Questionnaire = MINI
) -> tuple[SessionState, str]:
    """One turn through the three nodes in graph order; the next item becomes current."""
    applied = apply_values(state, output, questionnaire)
    counted, reask_item, limit_skip = count_reasks(applied, output, questionnaire)
    next_id = choose_next_item(counted, output, reask_item, limit_skip, questionnaire)
    return counted.model_copy(update={"current_item": next_id}), next_id


def test_next_goes_to_first_enabled_unclosed_item() -> None:
    # Q7_1 comes before the open Q7_2 in questionnaire order.
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, frozenset({"Q4"}))
    output = a_output(Action.NEXT, a_value("Q4_1.years", 10), a_value("Q4_1.period", "long"))
    assert _turn(session, output)[1] == "Q7_1"


def test_earlier_open_item_comes_before_later_ones() -> None:
    # The order decides, not where the turn was: the open Q4 comes before Q7_2.
    session = _session(MINI, "Q7_1")
    output = a_output(Action.NEXT, a_value("Q7_1.amount", 2))
    assert _turn(session, output)[1] == "Q4"


@pytest.mark.parametrize("action", [Action.HOLD, Action.SKIP, Action.CORRECT])
def test_other_moving_actions_follow_the_same_rule(action: Action) -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, frozenset({"Q4"}))
    output = a_output(action, a_value("Q4_1.years", 10), targets=("Q4_1.period",))
    assert _turn(session, output)[1] == "Q7_1"


def test_correct_reopening_subitem_goes_there_then_back() -> None:
    # Review Focus 3: Q4 corrected to yes makes Q4_1 apply; after Q4_1 the open Q7_2 follows.
    session = _session(MINI, "Q7_2", {"Q4.answer": False}, frozenset({"Q4", "Q7_1"}))
    session, next_id = _turn(
        session, a_output(Action.CORRECT, a_value("Q4.answer", True, status="CORRECTION"))
    )
    assert next_id == "Q4_1"
    assert "Q7_2" not in session.closed
    output = a_output(Action.NEXT, a_value("Q4_1.years", 10), a_value("Q4_1.period", "long"))
    assert _turn(session, output)[1] == "Q7_2"


def test_confirm_previous_item_then_back() -> None:
    session = _session(MINI, "Q7_2", {"Q7_1.amount": 2}, frozenset({"Q4", "Q7_1"}))
    confirm = a_output(
        Action.CONFIRM,
        a_value("Q7_2[soju].amount", 1, status="CONFLICT", save=False),
        targets=("Q7_1.amount",),
        reason="CONFLICT_MAX_BELOW_USUAL",
    )
    session, next_id = _turn(session, confirm)
    assert next_id == "Q7_1"
    resolved = a_output(Action.CORRECT, a_value("Q7_1.amount", 1, status="CORRECTION"))
    assert _turn(session, resolved)[1] == "Q7_2"


def test_reask_and_confirm_return_the_reask_item() -> None:
    session = _session(MINI, "Q7_2", closed=frozenset({"Q4"}))
    output = a_output(Action.REASK, targets=("Q7_1.amount",))
    assert choose_next_item(session, output, "Q7_1", False, MINI) == "Q7_1"


def test_redirect_stays() -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, frozenset({"Q4"}))
    assert _turn(session, a_output(Action.REDIRECT))[1] == "Q4_1"


def test_limit_skip_moves_on() -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, frozenset({"Q4"}))
    session = session.model_copy(update={"reask_item": "Q4_1", "reask_count": 2})
    output = a_output(Action.REASK, targets=("Q4_1.years",), reason="MISSING_FIELD")
    assert _turn(session, output)[1] == "Q7_1"


@pytest.mark.parametrize(
    "output",
    [
        a_output(Action.NEXT, a_value("Q7_2[soju].amount", 3), a_value("Q7_2[soju].unit", "glass")),
        a_output(Action.SKIP, targets=("Q7_2[soju].amount",), reason="REFUSED"),
    ],
    ids=["next", "skip"],
)
def test_end_when_nothing_left(output: AOutput) -> None:
    session = _session(MINI, "Q7_2", {"Q4.answer": False}, frozenset({"Q4", "Q7_1"}))
    assert _turn(session, output)[1] == END_ITEM == "END"


@pytest.mark.parametrize(
    ("questionnaire", "session", "output", "expected"),
    [
        # Q4 = no: Q4_1 is NOT_APPLICABLE.
        (MINI, _session(MINI, "Q4"), a_output(Action.NEXT, a_value("Q4.answer", False)), "Q7_1"),
        # Q4 held without a value: Q4_1 is PARENT_UNANSWERED.
        (
            MINI,
            _session(MINI, "Q4"),
            a_output(Action.HOLD, targets=("Q4.answer",), reason="UNCERTAIN"),
            "Q7_1",
        ),
        # Q7 does not drink: Q7_1 and Q7_2 are NOT_APPLICABLE; Q8_1 is next.
        (
            NATIONAL,
            _session(NATIONAL, "Q7", closed=frozenset(i.id for i in NATIONAL.items[:23])),
            a_output(Action.NEXT, a_value("Q7.does_not_drink", True)),
            "Q8_1",
        ),
    ],
    ids=["not_applicable", "parent_unanswered", "national_does_not_drink"],
)
def test_not_applicable_and_parent_unanswered_items_are_skipped(
    questionnaire: Questionnaire, session: SessionState, output: AOutput, expected: str
) -> None:
    assert _turn(session, output, questionnaire)[1] == expected


class _State(TypedDict, total=False):
    updated_session: SessionState
    a_output: AOutput
    reask_item: str | None
    limit_skip: bool
    next_item_id: str
    unrelated: str


async def _run_node(session: SessionState, output: AOutput) -> dict[str, object]:
    final, events = await run_node(
        _State,
        next_item_node,
        NextItemIn,
        {
            "updated_session": session,
            "a_output": output,
            "reask_item": None,
            "limit_skip": False,
            "unrelated": "kept",
        },
        make_ports(load_mini()),
    )
    assert events == []
    return final


@pytest.mark.asyncio
async def test_node_moves_current_item_to_the_next_item() -> None:
    session = _session(MINI, "Q4", {"Q4.answer": False}, frozenset({"Q4"}))
    output = a_output(Action.NEXT, a_value("Q4.answer", False))
    final = await _run_node(session, output)
    assert final == {
        "updated_session": session.model_copy(update={"current_item": "Q7_1"}),
        "a_output": output,
        "reask_item": None,
        "limit_skip": False,
        "unrelated": "kept",
        "next_item_id": "Q7_1",
    }


@pytest.mark.asyncio
async def test_node_ends_the_session_at_end() -> None:
    closed = frozenset(item.id for item in MINI.items)
    session = _session(MINI, "Q7_2", {"Q4.answer": False}, closed)
    final = await _run_node(session, a_output(Action.NEXT))
    # current_item stays on the last item asked; only the status changes (design 6.5).
    assert final["updated_session"] == session.model_copy(update={"status": SessionStatus.ENDED})
    assert final["next_item_id"] == "END"
