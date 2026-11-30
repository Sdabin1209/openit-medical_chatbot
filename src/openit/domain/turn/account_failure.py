"""Failure accounting: consecutive counted failures abort the session (Q20, Q69, Q72)."""

from typing import Final

from pydantic import BaseModel, ConfigDict

from openit.domain.types import SessionState, SessionStatus, TurnFailure

MAX_FAILURE_STREAK: Final = 3


def account_failure(state: SessionState, failure: TurnFailure) -> SessionState:
    """Add a counted failure to the streak (the third aborts); other failures change nothing.

    A failure on an ended session is not counted either: only a revisit runs on one, and
    failing it must not abort the finished questionnaire (revisit spec item 3).
    """
    if not failure.counted or state.status is SessionStatus.ENDED:
        return state
    streak = state.failure_streak + 1
    update: dict[str, object] = {"failure_streak": streak}
    if streak >= MAX_FAILURE_STREAK:
        update["status"] = SessionStatus.ABORTED
    return state.model_copy(update=update)


def reset_failures(state: SessionState) -> SessionState:
    """A successful turn ends the streak."""
    return state.model_copy(update={"failure_streak": 0})


class AccountFailureIn(BaseModel):
    """The turn-start `session` only: the turn's `updated_session` is thrown away (Q72)."""

    model_config = ConfigDict(frozen=True)

    session: SessionState
    failure: TurnFailure


class AccountFailureOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState


def account_failure_node(state: AccountFailureIn) -> AccountFailureOut:
    """A failed turn leaves the turn-start state with only the failure counted (Q20, Q72)."""
    return AccountFailureOut(updated_session=account_failure(state.session, state.failure))
