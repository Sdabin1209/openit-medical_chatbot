"""Failure accounting: consecutive counted failures abort the session (Q20, Q69, Q72)."""

from typing import Final

from openit.domain.types import SessionState, SessionStatus, TurnFailure

MAX_FAILURE_STREAK: Final = 3


def account_failure(state: SessionState, failure: TurnFailure) -> SessionState:
    """Add a counted failure to the streak (the third aborts); other failures change nothing."""
    if not failure.counted:
        return state
    streak = state.failure_streak + 1
    update: dict[str, object] = {"failure_streak": streak}
    if streak >= MAX_FAILURE_STREAK:
        update["status"] = SessionStatus.ABORTED
    return state.model_copy(update=update)


def reset_failures(state: SessionState) -> SessionState:
    """A successful turn ends the streak."""
    return state.model_copy(update={"failure_streak": 0})
