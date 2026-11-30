"""Applying the interpreter's values: saved values, blank reasons and closed items."""

from collections.abc import Mapping
from typing import cast

from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.enablement import enablement
from openit.domain.ports import Ports
from openit.domain.progress import close_filled_items, values_to_save
from openit.domain.types import (
    Action,
    AOutput,
    Enablement,
    Questionnaire,
    SavedValue,
    SessionState,
)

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


def apply_values(
    state: SessionState, output: AOutput, questionnaire: Questionnaire
) -> SessionState:
    """The state after A's output is applied (design 6.3, 10.5, 10.6, 10.7).

    Saved values replace older ones and clear their blank reasons. HOLD and SKIP leave
    their targets blank: a target A does not save in this output loses an older value and
    gets A's reason code as the blank reason (Q100). An item these values
    make applicable again is reopened, so a correction asks it again (requirements §4).
    The current item is closed by NEXT, HOLD and SKIP, and by CORRECT when a value of
    it was saved. Last, every applicable item whose fields are all saved is closed,
    which keeps a reopened item closed when its answers are all still saved (Q82).

    Only the keys A saves and its targets are looked up first: a key the questionnaire
    does not have raises KeyError (Q64) and nothing of A's output is applied. A value
    that is not saved and not a target is never used, so its key is not checked.
    """
    to_save = values_to_save(output)
    for key in (*(value.key for value in to_save), *(output.targets or ())):
        questionnaire.item_of(key)
    saved = dict(state.saved)
    blank_reasons = dict(state.blank_reasons)
    for value in to_save:
        saved[value.key] = cast(SavedValue, value.value)  # values_to_save drops nulls
        blank_reasons.pop(value.key, None)
    if output.action in _BLANKING:
        kept = {value.key for value in to_save}
        for key in output.targets or ():
            if key not in kept:
                saved.pop(key, None)
                blank_reasons[key] = output.reason or ""

    # Blank reasons of a reopened item stay until a later answer replaces them.
    closed = set(state.closed) - _reenabled(state.saved, saved, questionnaire)
    current = state.current_item
    if current is not None and (
        output.action in _CLOSING
        or (
            output.action is Action.CORRECT
            and any(questionnaire.item_of(value.key).id == current for value in to_save)
        )
    ):
        closed.add(current)
    applied = state.model_copy(
        update={"saved": saved, "blank_reasons": blank_reasons, "closed": frozenset(closed)}
    )
    return close_filled_items(applied, questionnaire)


def _reenabled(
    before: Mapping[str, SavedValue], after: Mapping[str, SavedValue], questionnaire: Questionnaire
) -> set[str]:
    """Items that apply with `after` but did not with `before`."""
    return {
        item.id
        for item in questionnaire.items
        if enablement(item, questionnaire, before) is not Enablement.ENABLED
        and enablement(item, questionnaire, after) is Enablement.ENABLED
    }


def apply_values_node(state: ApplyValuesIn, runtime: Runtime[Ports]) -> ApplyValuesOut:
    updated = apply_values(state.session, state.a_output, runtime.context.questionnaire)
    return ApplyValuesOut(updated_session=updated)
