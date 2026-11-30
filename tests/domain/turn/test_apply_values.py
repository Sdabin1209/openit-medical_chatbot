from typing import TypedDict

import pytest

from openit.domain.progress import first_open_item
from openit.domain.turn.apply_values import ApplyValuesIn, apply_values, apply_values_node
from openit.domain.types import Action, AOutput, SessionState
from tests.domain.turn.fakes import a_output, a_value, load_mini, make_ports, make_session, run_node

MINI = load_mini().questionnaire


def test_saves_only_save_true_non_null() -> None:
    output = a_output(
        Action.NEXT,
        a_value("Q4_1.years", 10),
        a_value("Q4_1.period", "long", save=False),
        a_value("Q7_1.amount", None, status="MISSING"),
    )
    new = apply_values(make_session(MINI, "Q4_1", {"Q4.answer": True}), output, MINI)
    assert new.saved == {"Q4.answer": True, "Q4_1.years": 10}


def test_corrected_value_replaces_the_saved_one() -> None:
    output = a_output(Action.CORRECT, a_value("Q4_1.years", 12, status="CORRECTION"))
    new = apply_values(
        make_session(MINI, "Q4_1", {"Q4.answer": True, "Q4_1.years": 10}), output, MINI
    )
    assert new.saved == {"Q4.answer": True, "Q4_1.years": 12}


@pytest.mark.parametrize(
    ("action", "reason", "expected_reason"),
    [
        (Action.HOLD, "UNCERTAIN", "UNCERTAIN"),
        (Action.SKIP, "REQUEST_SKIP", "REQUEST_SKIP"),
        # A reason code is copied, never made up; a missing one is "" (design 10.7, Q64).
        (Action.SKIP, None, ""),
    ],
)
def test_hold_blanks_its_targets(action: Action, reason: str | None, expected_reason: str) -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True, "Q4_1.years": 10})
    output = a_output(action, targets=("Q4_1.years", "Q4_1.period"), reason=reason)
    new = apply_values(session, output, MINI)
    # HOLD and SKIP leave their targets blank: an older value of a target goes (Q100, which
    # replaces Q64's "keep it"), so the form says what the counselor says.
    assert new.saved == {"Q4.answer": True}
    assert new.blank_reasons == {"Q4_1.years": expected_reason, "Q4_1.period": expected_reason}


def test_hold_keeps_a_target_it_saves_in_the_same_output() -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True, "Q4_1.years": 10})
    output = a_output(
        Action.HOLD,
        a_value("Q4_1.years", 12),
        targets=("Q4_1.years", "Q4_1.period"),
        reason="UNCERTAIN",
    )
    new = apply_values(session, output, MINI)
    assert new.saved == {"Q4.answer": True, "Q4_1.years": 12}
    assert new.blank_reasons == {"Q4_1.period": "UNCERTAIN"}


def test_hold_on_a_branch_answer_hides_the_branch_and_keeps_its_values() -> None:
    session = make_session(MINI, "Q4", {"Q4.answer": True, "Q4_1.years": 10})
    output = a_output(Action.HOLD, targets=("Q4.answer",), reason="UNCERTAIN")
    new = apply_values(session, output, MINI)
    # Q4_1 no longer applies; its own values stay stored and hidden, as for any branch (Q79).
    assert new.saved == {"Q4_1.years": 10}
    assert new.blank_reasons == {"Q4.answer": "UNCERTAIN"}
    assert "Q4" in new.closed
    assert first_open_item(new, MINI) != "Q4_1"


def test_saved_value_clears_blank_reason() -> None:
    session = make_session(
        MINI,
        "Q4_1",
        {"Q4.answer": True},
        blank_reasons={"Q4_1.years": "UNCERTAIN", "Q4_1.period": "UNCERTAIN"},
    )
    new = apply_values(session, a_output(Action.CORRECT, a_value("Q4_1.years", 10)), MINI)
    assert new.blank_reasons == {"Q4_1.period": "UNCERTAIN"}


@pytest.mark.parametrize(
    ("action", "closes_current"),
    [
        (Action.NEXT, True),
        (Action.HOLD, True),
        (Action.SKIP, True),
        (Action.REASK, False),
        (Action.CONFIRM, False),
        (Action.REDIRECT, False),
    ],
)
def test_which_actions_close_the_current_item(action: Action, closes_current: bool) -> None:
    session = make_session(MINI, "Q4", closed=frozenset({"Q7_2"}))
    new = apply_values(session, a_output(action), MINI)
    assert new.closed == ({"Q4", "Q7_2"} if closes_current else {"Q7_2"})


def test_correct_of_earlier_item_does_not_close_current() -> None:
    session = make_session(MINI, "Q7_1", {"Q4.answer": True}, closed=frozenset({"Q4"}))
    output = a_output(Action.CORRECT, a_value("Q4.answer", False, status="CORRECTION"))
    new = apply_values(session, output, MINI)
    assert new.closed == {"Q4"}
    assert new.saved == {"Q4.answer": False}


def test_correct_of_current_item_closes_it() -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True}, closed=frozenset({"Q4"}))
    output = a_output(
        Action.CORRECT,
        a_value("Q4.answer", True, status="CORRECTION"),
        a_value("Q4_1.years", 10, status="CORRECTION"),
    )
    assert apply_values(session, output, MINI).closed == {"Q4", "Q4_1"}


def test_correct_with_unsaved_current_value_does_not_close_it() -> None:
    # Only a value that is saved counts as "a value of current_item" (design 10.6).
    session = make_session(MINI, "Q4_1", {"Q4.answer": True}, closed=frozenset({"Q4"}))
    output = a_output(Action.CORRECT, a_value("Q4_1.years", 10, save=False))
    assert apply_values(session, output, MINI).closed == {"Q4"}


def test_item_with_all_fields_saved_is_closed() -> None:
    # Q82: Q4_1 is ENABLED once Q4 is yes, and both its fields are saved in the same turn.
    output = a_output(
        Action.NEXT,
        a_value("Q4.answer", True),
        a_value("Q4_1.years", 10),
        a_value("Q4_1.period", "long"),
    )
    assert apply_values(make_session(MINI, "Q4"), output, MINI).closed == {"Q4", "Q4_1"}


def test_partially_saved_item_stays_open() -> None:
    output = a_output(
        Action.NEXT,
        a_value("Q4.answer", True),
        a_value("Q4_1.years", 10),
        a_value("Q7_1[soju].amount", 2),
        a_value("Q7_1[soju].unit", "bottle"),
    )
    assert apply_values(make_session(MINI, "Q4"), output, MINI).closed == {"Q4"}


def test_not_enabled_item_with_all_fields_saved_stays_open() -> None:
    # Q82 closes ENABLED items only; Q4 = no makes Q4_1 not applicable.
    session = make_session(MINI, "Q4", {"Q4_1.years": 10, "Q4_1.period": "long"})
    output = a_output(Action.NEXT, a_value("Q4.answer", False))
    assert apply_values(session, output, MINI).closed == {"Q4"}


def test_apply_leaves_the_other_fields_alone() -> None:
    session = make_session(MINI, "Q4", reask_item="Q4", reask_count=1)
    new = apply_values(session, a_output(Action.REDIRECT), MINI)
    assert new == session


class _State(TypedDict, total=False):
    session: SessionState
    a_output: AOutput
    updated_session: SessionState
    unrelated: str


@pytest.mark.asyncio
async def test_node_writes_only_the_updated_session() -> None:
    session = make_session(MINI, "Q4")
    output = a_output(Action.NEXT, a_value("Q4.answer", True))
    final, events = await run_node(
        _State,
        apply_values_node,
        ApplyValuesIn,
        {"session": session, "a_output": output, "unrelated": "kept"},
        make_ports(load_mini()),
    )
    assert final == {
        "session": session,
        "a_output": output,
        "unrelated": "kept",
        "updated_session": apply_values(session, output, MINI),
    }
    assert events == []


def test_unknown_hold_target_is_not_stored() -> None:
    """A key the questionnaire lacks raises KeyError, which the graph turns into
    UNBUILDABLE (Q64), instead of being stored as a blank reason."""
    session = make_session(MINI, "Q4_1", {"Q4.answer": True})
    output = a_output(Action.HOLD, targets=("Q4_1.period", "Q9.unknown"), reason="UNCERTAIN")
    with pytest.raises(KeyError) as caught:
        apply_values(session, output, MINI)
    assert caught.value.args == ("Q9.unknown",)


def test_unknown_saved_key_is_not_stored() -> None:
    session = make_session(MINI, "Q4_1", {"Q4.answer": True})
    output = a_output(Action.NEXT, a_value("Q4_1.years", 10), a_value("Q9.unknown", 1))
    with pytest.raises(KeyError) as caught:
        apply_values(session, output, MINI)
    assert caught.value.args == ("Q9.unknown",)


def test_unknown_unsaved_non_target_key_is_ignored() -> None:
    """A key that is neither saved nor a target is not looked up, so it cannot make the
    turn UNBUILDABLE and nothing of it is stored (Q64)."""
    session = make_session(MINI, "Q4_1", {"Q4.answer": True})
    output = a_output(Action.NEXT, a_value("Q4_1.years", 10), a_value("Q9.unknown", 1, save=False))
    new = apply_values(session, output, MINI)
    assert new.saved["Q4_1.years"] == 10
    assert "Q9.unknown" not in new.saved
    assert "Q9.unknown" not in new.blank_reasons
