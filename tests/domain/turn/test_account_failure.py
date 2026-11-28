import pytest

from openit.domain.turn.account_failure import account_failure, reset_failures
from openit.domain.types import FailureKind, SessionState, SessionStatus, TurnFailure
from tests.domain.turn.fakes import load_mini, make_session

COUNTED = [
    FailureKind.FORMAT_VIOLATION,
    FailureKind.SERVER_ERROR,
    FailureKind.TIMEOUT_AFTER_FIRST_TOKEN,
    FailureKind.TRUNCATED,
    FailureKind.UNBUILDABLE,
]


def _session(streak: int) -> SessionState:
    return make_session(load_mini().questionnaire, "Q4").model_copy(
        update={"failure_streak": streak}
    )


@pytest.mark.parametrize("kind", COUNTED)
def test_counted_failure_increments(kind: FailureKind) -> None:
    result = account_failure(_session(0), TurnFailure(kind=kind))
    assert result.failure_streak == 1
    assert result.status is SessionStatus.ACTIVE


def test_third_counted_failure_aborts() -> None:
    result = account_failure(_session(2), TurnFailure(kind=FailureKind.SERVER_ERROR))
    assert result.failure_streak == 3
    assert result.status is SessionStatus.ABORTED


def test_no_response_neither_counts_nor_resets() -> None:
    state = _session(2)
    assert account_failure(state, TurnFailure(kind=FailureKind.NO_RESPONSE)) == state


def test_success_resets_streak() -> None:
    result = reset_failures(_session(2))
    assert result.failure_streak == 0
    assert result.status is SessionStatus.ACTIVE
