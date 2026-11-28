"""Choosing the next item from the questionnaire order and enable conditions, not A's next_item."""

from typing import Final

from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.enablement import enablement
from openit.domain.ports import Ports
from openit.domain.types import (
    REASKING_ACTIONS,
    Action,
    AOutput,
    Enablement,
    Questionnaire,
    SessionState,
    SessionStatus,
)

# What follows the last item (requirements §16 "문항").
END_ITEM: Final = "END"


class NextItemIn(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    a_output: AOutput
    # Required, so a graph that forgets to wire count_reasks fails loudly.
    reask_item: str | None
    limit_skip: bool


class NextItemOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    next_item_id: str


def choose_next_item(
    state: SessionState,
    output: AOutput,
    reask_item: str | None,
    limit_skip: bool,
    questionnaire: Questionnaire,
) -> str:
    """The item to ask next, or END (design 6.5; requirements §4 "다음 문항", Q75, Q79).

    A REASK or CONFIRM asks `reask_item` again and a REDIRECT asks `current_item` again.
    A limit skip and every other action go to the first item in questionnaire order
    that applies (ENABLED) and is not closed; with none left it is END.
    """
    if not limit_skip:
        if output.action in REASKING_ACTIONS:
            if reask_item is None:
                raise ValueError("a REASK or CONFIRM needs the item it asks again")
            return reask_item
        if output.action is Action.REDIRECT:
            if state.current_item is None:
                raise ValueError("a REDIRECT needs a current_item")
            return state.current_item
    return first_open_item(state, questionnaire)


def first_open_item(state: SessionState, questionnaire: Questionnaire) -> str:
    """The first item in questionnaire order that applies (ENABLED) and is not closed, or END."""
    for item in questionnaire.items:
        if (
            item.id not in state.closed
            and enablement(item, questionnaire, state.saved) is Enablement.ENABLED
        ):
            return item.id
    return END_ITEM


def next_item_node(state: NextItemIn, runtime: Runtime[Ports]) -> NextItemOut:
    session = state.updated_session
    next_id = choose_next_item(
        session, state.a_output, state.reask_item, state.limit_skip, runtime.context.questionnaire
    )
    if next_id == END_ITEM:
        updated = session.model_copy(update={"status": SessionStatus.ENDED})
    else:
        updated = session.model_copy(update={"current_item": next_id})
    return NextItemOut(updated_session=updated, next_item_id=next_id)
