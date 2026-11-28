"""Interpreter (A) input: the training shape, filled from the session and the questionnaire."""

from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.enablement import enablement
from openit.domain.ports import Ports
from openit.domain.types import (
    AInput,
    Enablement,
    Item,
    Questionnaire,
    SessionState,
    StateEntry,
)

ANSWERED = "ANSWERED"


class InterpreterInputIn(BaseModel):
    model_config = ConfigDict(frozen=True)

    session: SessionState
    utterance: str


class InterpreterInputOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    a_input: AInput


def build_a_input(state: SessionState, utterance: str, questionnaire: Questionnaire) -> AInput:
    """A's input for a turn on `state.current_item` (design 6.1, 10.2).

    `state` holds the saved values of the current item, the previous item and the
    current item's reference items, plus the unsaved targets of the current item's
    pending re-ask with the status A gave them and no value.
    """
    if state.current_item is None:
        raise ValueError("A's input needs a current_item")
    if state.last_reply is None:
        raise ValueError("A's input needs a last_reply")
    current = questionnaire.item(state.current_item)
    shown = {current.id, *current.references}
    previous = _previous_item(current, questionnaire, state)
    if previous is not None:
        shown.add(previous.id)
    entries = {
        field.key: StateEntry(status=ANSWERED, value=state.saved[field.key])
        for item in questionnaire.items
        if item.id in shown
        for field in item.fields
        if field.key in state.saved
    }
    if state.pending is not None and state.pending.item_id == current.id:
        for key, status in state.pending.fields.items():
            if key not in state.saved:
                entries[key] = StateEntry(status=status, value=None)
    return AInput(
        question_id=current.id,
        current_question=state.last_reply,
        user_utterance=utterance,
        state=entries,
    )


def _previous_item(item: Item, questionnaire: Questionnaire, state: SessionState) -> Item | None:
    """The nearest item before `item` in questionnaire order that applies (ENABLED)."""
    for candidate in reversed(questionnaire.items[: questionnaire.index(item.id)]):
        if enablement(candidate, questionnaire, state.saved) is Enablement.ENABLED:
            return candidate
    return None


def interpreter_input_node(
    state: InterpreterInputIn, runtime: Runtime[Ports]
) -> InterpreterInputOut:
    a_input = build_a_input(state.session, state.utterance, runtime.context.questionnaire)
    return InterpreterInputOut(a_input=a_input)
