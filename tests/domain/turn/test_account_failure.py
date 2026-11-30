import operator
from typing import Annotated, TypedDict

import pytest

from openit.domain.turn.account_failure import (
    AccountFailureIn,
    account_failure,
    account_failure_node,
    reset_failures,
)
from openit.domain.types import (
    FailureKind,
    ModelErrorRecord,
    SessionState,
    SessionStatus,
    TurnFailure,
)
from tests.domain.turn.fakes import load_mini, make_ports, make_session, run_node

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


@pytest.mark.parametrize("kind", COUNTED)
def test_failure_on_an_ended_session_is_not_counted(kind: FailureKind) -> None:
    """Only a revisit runs on an ended session; failing it must not abort the finished
    questionnaire (revisit spec item 3)."""
    ended = _session(2).model_copy(update={"status": SessionStatus.ENDED})
    assert account_failure(ended, TurnFailure(kind=kind)) == ended


def test_success_resets_streak() -> None:
    result = reset_failures(_session(2))
    assert result.failure_streak == 0
    assert result.status is SessionStatus.ACTIVE


class _State(TypedDict, total=False):
    session: SessionState
    failure: TurnFailure
    updated_session: SessionState
    model_errors: Annotated[list[ModelErrorRecord], operator.add]


@pytest.mark.asyncio
async def test_node_counts_on_the_turn_start_session_only() -> None:
    """The node reads `session`, never the turn's `updated_session`: a failed turn is
    thrown away whole and keeps only the count (Q72)."""
    start = _session(1)
    half_done = start.model_copy(update={"saved": {"Q4.answer": True}, "current_item": "Q4_1"})
    failure = TurnFailure(kind=FailureKind.TRUNCATED)
    final, events = await run_node(
        _State,
        account_failure_node,
        AccountFailureIn,
        {"session": start, "failure": failure, "updated_session": half_done},
        make_ports(load_mini()),
    )

    assert final["updated_session"] == account_failure(start, failure)
    assert final["session"] == start
    assert events == []
