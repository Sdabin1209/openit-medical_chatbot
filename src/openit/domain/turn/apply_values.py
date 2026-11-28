"""Applying the interpreter's values: saved values, blank reasons and closed items."""

from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.enablement import enablement
from openit.domain.ports import Ports
from openit.domain.types import Action, AOutput, AValue, Enablement, Questionnaire, SessionState

# Actions after which the item being asked is done (requirements §4 "다음 문항", Q79).
_CLOSING = frozenset({Action.NEXT, Action.HOLD, Action.SKIP})
_BLANKING = frozenset({Action.HOLD, Action.SKIP})


class ApplyValuesIn(BaseModel):
    model_config = ConfigDict(frozen=True)

    session: SessionState
    a_output: AOutput


class ApplyValuesOut(BaseModel):
    model_config = ConfigDict(frozen=True)

    updated_session: SessionState


def values_to_save(output: AOutput) -> tuple[AValue, ...]:
    """A's values marked `save` that hold a value; a null has nothing to save (design 10.6)."""
    return tuple(value for value in output.values if value.save and value.value is not None)


def apply_values(
    state: SessionState, output: AOutput, questionnaire: Questionnaire
) -> SessionState:
    """The state after A's output is applied (design 6.3, 10.5, 10.6, 10.7).

    Saved values replace older ones and clear their blank reasons. HOLD and SKIP give
    their unsaved targets A's reason code as the blank reason. The current item is
    closed by NEXT, HOLD and SKIP, and by CORRECT when a value of it was saved; then
    every applicable item whose fields are all saved is closed too (Q82).
    """
    to_save = values_to_save(output)
    saved = dict(state.saved)
    blank_reasons = dict(state.blank_reasons)
    for value in to_save:
        assert value.value is not None  # values_to_save keeps non-null values only
        saved[value.key] = value.value
        blank_reasons.pop(value.key, None)
    if output.action in _BLANKING:
        for key in output.targets or ():
            if key not in saved:
                blank_reasons[key] = output.reason or ""

    closed = set(state.closed)
    current = state.current_item
    if current is not None and (
        output.action in _CLOSING
        or (
            output.action is Action.CORRECT
            and any(questionnaire.item_of(value.key).id == current for value in to_save)
        )
    ):
        closed.add(current)
    closed.update(
        item.id
        for item in questionnaire.items
        if all(field.key in saved for field in item.fields)
        and enablement(item, questionnaire, saved) is Enablement.ENABLED
    )
    return state.model_copy(
        update={"saved": saved, "blank_reasons": blank_reasons, "closed": frozenset(closed)}
    )


def apply_values_node(state: ApplyValuesIn, runtime: Runtime[Ports]) -> ApplyValuesOut:
    updated = apply_values(state.session, state.a_output, runtime.context.questionnaire)
    return ApplyValuesOut(updated_session=updated)
