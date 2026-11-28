"""Counting re-asks of one item and skipping the item at the limit."""

from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.ports import Ports
from openit.domain.types import REASK_LIMIT, Action, AOutput, Questionnaire, SessionState

# The third REASK or CONFIRM of one item in a row skips it: one question, two re-asks (Q21).
REASK_LIMIT_COUNT = 3
_REASKING = frozenset({Action.REASK, Action.CONFIRM})


class CountReasksIn(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    a_output: AOutput


class CountReasksOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    reask_item: str | None
    limit_skip: bool


def count_reasks(
    state: SessionState, output: AOutput, questionnaire: Questionnaire
) -> tuple[SessionState, str | None, bool]:
    """The new state, the item a REASK or CONFIRM asks again, and whether it hit the limit.

    Design 6.4: the re-asked item is the item of the first target, or `current_item`
    when there is no target. Re-asks of the same item in a row count up; another item
    starts at 1; REDIRECT leaves the count; any other action resets it. At the limit
    the item is closed, its unsaved targets get REASK_LIMIT and the count resets.
    """
    if output.action is Action.REDIRECT:
        return state, None, False
    if output.action not in _REASKING:
        return state.model_copy(update={"reask_item": None, "reask_count": 0}), None, False

    targets = output.targets or ()
    item = questionnaire.item_of(targets[0]).id if targets else state.current_item
    if item is None:
        raise ValueError("a re-ask without targets needs a current_item")
    count = state.reask_count + 1 if item == state.reask_item else 1
    if count < REASK_LIMIT_COUNT:
        return state.model_copy(update={"reask_item": item, "reask_count": count}), item, False

    blank_reasons = dict(state.blank_reasons)
    for key in targets:
        if key not in state.saved:
            blank_reasons[key] = REASK_LIMIT
    skipped = state.model_copy(
        update={
            "closed": state.closed | {item},
            "blank_reasons": blank_reasons,
            "reask_item": None,
            "reask_count": 0,
        }
    )
    return skipped, item, True


def count_reasks_node(state: CountReasksIn, runtime: Runtime[Ports]) -> CountReasksOut:
    updated, reask_item, limit_skip = count_reasks(
        state.updated_session, state.a_output, runtime.context.questionnaire
    )
    return CountReasksOut(updated_session=updated, reask_item=reask_item, limit_skip=limit_skip)
