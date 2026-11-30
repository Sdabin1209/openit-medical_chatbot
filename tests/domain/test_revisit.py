"""Which finished items a patient can revisit, and reopening one (Q97)."""

import pytest

from openit.domain.revisit import (
    REVISITABLE_STATUSES,
    ItemNotRevisitable,
    reopen,
    revisitable_items,
)
from openit.domain.turn.apply_values import apply_values
from openit.domain.types import REASK_LIMIT, Action, PendingReask, SessionState, SessionStatus
from tests.domain.turn.fakes import a_output, load_mini, make_session

MINI = load_mini().questionnaire


def _at_q7_2() -> SessionState:
    """Asking Q7_2: Q4 answered, Q4_1 held, Q7_1 limit-skipped."""
    return make_session(
        MINI,
        "Q7_2",
        {"Q4.answer": True, "Q4_1.years": 10},
        closed=frozenset({"Q4", "Q4_1", "Q7_1"}),
        blank_reasons={
            "Q4_1.period": "UNCERTAIN",
            "Q7_1[soju].amount": REASK_LIMIT,
            "Q7_1[soju].unit": REASK_LIMIT,
        },
    )


def _ended() -> SessionState:
    """Every item finished; the last one asked stays the current item."""
    return make_session(
        MINI,
        "Q7_2",
        {"Q4.answer": False},
        closed=frozenset({"Q4", "Q7_1", "Q7_2"}),
    ).model_copy(update={"status": SessionStatus.ENDED})


def test_finished_items_are_revisitable_and_the_current_one_is_not() -> None:
    # Answered (Q4), held (Q4_1) and limit-skipped (Q7_1) are in; current (Q7_2) is out.
    assert revisitable_items(_at_q7_2(), MINI) == {"Q4", "Q4_1", "Q7_1"}


def test_unreached_items_are_not_revisitable() -> None:
    state = make_session(MINI, "Q4_1", {"Q4.answer": True}, closed=frozenset({"Q4"}))
    assert revisitable_items(state, MINI) == {"Q4"}


def test_a_closed_item_that_no_longer_applies_is_not_revisitable() -> None:
    # Q4_1 was answered, then Q4 was corrected to "no": Q4_1 stays closed but is off.
    state = make_session(
        MINI,
        "Q7_1",
        {"Q4.answer": False, "Q4_1.years": 10},
        closed=frozenset({"Q4", "Q4_1"}),
    )
    assert revisitable_items(state, MINI) == {"Q4"}


def test_on_an_ended_session_every_finished_item_is_revisitable() -> None:
    # The current item of an ended session is the last one asked, finished like the rest.
    assert revisitable_items(_ended(), MINI) == {"Q4", "Q7_1", "Q7_2"}


@pytest.mark.parametrize("status", [SessionStatus.ABORTED, SessionStatus.CLOSED])
def test_nothing_is_revisitable_on_an_aborted_or_closed_session(status: SessionStatus) -> None:
    state = _at_q7_2().model_copy(update={"status": status})
    assert revisitable_items(state, MINI) == frozenset()


@pytest.mark.parametrize(
    "other",
    [{"questionnaire_version": "0.0.1-older"}, {"questionnaire_url": "https://example.test/other"}],
    ids=["older-version", "other-questionnaire"],
)
def test_nothing_is_revisitable_on_another_questionnaire_than_the_one_given(
    other: dict[str, str],
) -> None:
    """Only the active questionnaire's sessions take revisits: activation migrates only
    active sessions, and another questionnaire's results stay view-only (requirements §8)."""
    for state in (_at_q7_2(), _ended()):
        stale = state.model_copy(update=other)
        assert revisitable_items(stale, MINI) == frozenset()
        with pytest.raises(ItemNotRevisitable):
            reopen(stale, MINI, "Q4")


def test_the_revisitable_statuses_are_active_and_ended() -> None:
    assert {SessionStatus.ACTIVE, SessionStatus.ENDED} == REVISITABLE_STATUSES


def test_reopen_from_an_active_session_drops_the_other_items_reask() -> None:
    """Spec item 2: Y's pending re-ask and its count are dropped; its saved values stay."""
    pending = PendingReask(item_id="Q7_2", fields={"Q7_2[soju].unit": "MISSING"}, ask="ask")
    start = _at_q7_2().model_copy(
        update={
            "saved": {"Q4.answer": True, "Q4_1.years": 10, "Q7_2[soju].amount": 3},
            "pending": pending,
            "reask_item": "Q7_2",
            "reask_count": 2,
            "failure_streak": 1,
        }
    )

    reopened = reopen(start, MINI, "Q4_1")

    assert reopened == start.model_copy(
        update={
            "closed": frozenset({"Q4", "Q7_1"}),
            "current_item": "Q4_1",
            "pending": None,
            "reask_item": None,
            "reask_count": 0,
        }
    )


def test_reopen_from_an_ended_session_makes_it_active() -> None:
    reopened = reopen(_ended(), MINI, "Q4")

    assert reopened.status is SessionStatus.ACTIVE
    assert reopened.current_item == "Q4"
    assert reopened.closed == {"Q7_1", "Q7_2"}
    assert reopened.saved == {"Q4.answer": False}


_ASKING_Q4_1 = make_session(MINI, "Q4_1", {"Q4.answer": True}, closed=frozenset({"Q4"}))
_Q4_1_OFF = make_session(
    MINI, "Q7_1", {"Q4.answer": False, "Q4_1.years": 10}, closed=frozenset({"Q4", "Q4_1"})
)


@pytest.mark.parametrize(
    ("start", "item_id"),
    [
        (_ASKING_Q4_1, "Q4_1"),  # the current item
        (_ASKING_Q4_1, "Q7_1"),  # not reached yet
        (_Q4_1_OFF, "Q4_1"),  # no longer applies
        (_ASKING_Q4_1, "Q9"),  # not in the questionnaire
        (_ended().model_copy(update={"status": SessionStatus.ABORTED}), "Q4"),
    ],
    ids=["current", "unreached", "disabled", "unknown", "aborted"],
)
def test_reopen_refuses_an_item_that_is_not_revisitable_by_name(
    start: SessionState, item_id: str
) -> None:
    with pytest.raises(ItemNotRevisitable) as caught:
        reopen(start, MINI, item_id)

    assert caught.value.item_id == item_id
    assert item_id in str(caught.value)


def test_a_revisited_answer_held_on_the_next_turn_is_left_blank() -> None:
    # GPU run 3: "잘 모르겠어요" on a revisited item came back as HOLD; the old answer stayed
    # while the counselor said it would leave it blank. HOLD now blanks its targets (Q100).
    reopened = reopen(_ended(), MINI, "Q4")
    held = apply_values(
        reopened, a_output(Action.HOLD, targets=("Q4.answer",), reason="UNCERTAIN"), MINI
    )

    assert "Q4.answer" not in held.saved
    assert held.blank_reasons["Q4.answer"] == "UNCERTAIN"
    assert "Q4" in held.closed
