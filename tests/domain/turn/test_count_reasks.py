from typing import TypedDict

import pytest

from openit.domain.turn.count_reasks import CountReasksIn, count_reasks, count_reasks_node
from openit.domain.types import (
    REASK_LIMIT,
    Action,
    AOutput,
    Questionnaire,
    SavedValue,
    SessionState,
)
from tests.domain.turn.fakes import a_output, a_value, load_mini, make_ports, run_node

MINI = load_mini().questionnaire


def _session(
    questionnaire: Questionnaire,
    current_item: str,
    saved: dict[str, SavedValue] | None = None,
    reask_item: str | None = None,
    reask_count: int = 0,
) -> SessionState:
    return SessionState(
        questionnaire_url=questionnaire.url,
        questionnaire_version=questionnaire.version,
        saved=saved or {},
        closed=frozenset({"Q4"}),
        current_item=current_item,
        last_reply="counselor said this",
        reask_item=reask_item,
        reask_count=reask_count,
    )


def _reask(action: Action = Action.REASK, *targets: str) -> AOutput:
    return a_output(action, targets=targets or ("Q4_1.years",), reason="MISSING_FIELD")


def test_first_and_second_reask_are_counted() -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True})
    first, item, skip = count_reasks(session, _reask(), MINI)
    assert (first.reask_item, first.reask_count, item, skip) == ("Q4_1", 1, "Q4_1", False)
    second, item, skip = count_reasks(first, _reask(Action.CONFIRM), MINI)
    assert (second.reask_item, second.reask_count, item, skip) == ("Q4_1", 2, "Q4_1", False)
    assert second.closed == session.closed


def test_third_reask_same_item_is_limit_skip() -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, reask_item="Q4_1", reask_count=2)
    new, item, skip = count_reasks(session, _reask(), MINI)
    assert (item, skip) == ("Q4_1", True)
    # The skipped item is closed and the count starts over (Q21).
    assert new.closed == {"Q4", "Q4_1"}
    assert (new.reask_item, new.reask_count) == (None, 0)


def test_reask_on_another_item_restarts_count() -> None:
    # Review Focus 1: a third re-ask that moves to another item counts 1 for that item.
    session = _session(MINI, "Q7_2", reask_item="Q7_2", reask_count=2)
    output = _reask(Action.CONFIRM, "Q7_1[soju].amount", "Q7_2[soju].amount")
    new, item, skip = count_reasks(session, output, MINI)
    assert (new.reask_item, new.reask_count, item, skip) == ("Q7_1", 1, "Q7_1", False)
    assert new.closed == session.closed
    assert new.blank_reasons == {}


def test_redirect_keeps_count() -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, reask_item="Q4_1", reask_count=2)
    assert count_reasks(session, a_output(Action.REDIRECT), MINI) == (session, None, False)


@pytest.mark.parametrize("action", [Action.NEXT, Action.CORRECT, Action.HOLD, Action.SKIP])
def test_other_action_resets_count(action: Action) -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, reask_item="Q4_1", reask_count=2)
    new, item, skip = count_reasks(session, a_output(action), MINI)
    assert (new.reask_item, new.reask_count, item, skip) == (None, 0, None, False)
    assert new.model_copy(update={"reask_item": "Q4_1", "reask_count": 2}) == session


def test_limit_sets_reask_limit_on_unsaved_targets() -> None:
    # The value saved this turn (by apply_values) stays and gets no blank reason (Q21).
    session = _session(
        MINI, "Q4_1", {"Q4.answer": True, "Q4_1.years": 10}, reask_item="Q4_1", reask_count=2
    )
    new, _, skip = count_reasks(session, _reask(Action.REASK, "Q4_1.years", "Q4_1.period"), MINI)
    assert skip
    assert new.saved == session.saved
    assert new.blank_reasons == {"Q4_1.period": REASK_LIMIT}


@pytest.mark.parametrize("targets", [None, ()], ids=["no_targets_key", "empty_targets"])
def test_reask_without_targets_uses_current_item(targets: tuple[str, ...] | None) -> None:
    # Design 6.4 [D]: the untrained shape is not detected (Q64); current_item is re-asked.
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, reask_item="Q4_1", reask_count=1)
    output = a_output(Action.REASK, a_value("Q4_1.years", None, status="MISSING"), targets=targets)
    new, item, skip = count_reasks(session, output, MINI)
    assert (new.reask_item, new.reask_count, item, skip) == ("Q4_1", 2, "Q4_1", False)


class _State(TypedDict, total=False):
    updated_session: SessionState
    a_output: AOutput
    reask_item: str | None
    limit_skip: bool
    unrelated: str


@pytest.mark.parametrize(
    ("output", "reask_item", "limit_skip"),
    [(_reask(), "Q4_1", True), (a_output(Action.NEXT), None, False)],
    ids=["limit_skip", "reset"],
)
@pytest.mark.asyncio
async def test_node_writes_the_session_reask_item_and_limit_skip(
    output: AOutput, reask_item: str | None, limit_skip: bool
) -> None:
    session = _session(MINI, "Q4_1", {"Q4.answer": True}, reask_item="Q4_1", reask_count=2)
    final, events = await run_node(
        _State,
        count_reasks_node,
        CountReasksIn,
        {"updated_session": session, "a_output": output, "unrelated": "kept"},
        make_ports(load_mini()),
    )
    new, _, _ = count_reasks(session, output, MINI)
    assert final == {
        "updated_session": new,
        "a_output": output,
        "unrelated": "kept",
        "reask_item": reask_item,
        "limit_skip": limit_skip,
    }
    assert events == []
