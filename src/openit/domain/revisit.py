"""Pure functions about revisiting a finished item (Q97): which items can be, and reopening one.

Like `progress`, this is a shared pure-function module, not a node: the application asks
it which items to offer and the turn graph reopens the item before asking it again.
"""

from typing import Final

from openit.domain.enablement import enablement
from openit.domain.types import Enablement, Questionnaire, SessionState, SessionStatus

# A revisit runs on a questionnaire in progress or finished, never on an aborted or closed one.
REVISITABLE_STATUSES: Final = frozenset({SessionStatus.ACTIVE, SessionStatus.ENDED})


class ItemNotRevisitable(Exception):
    """The item is not one `revisitable_items` offers: current, turned off, not reached
    yet, not in the questionnaire, the session is neither active nor ended, or it is not
    a session of the questionnaire given (the active one)."""

    def __init__(self, item_id: str) -> None:
        super().__init__(f"item {item_id!r} cannot be revisited")
        self.item_id = item_id


def revisitable_items(state: SessionState, questionnaire: Questionnaire) -> frozenset[str]:
    """The finished items the patient can answer again: closed and applying (ENABLED).

    `questionnaire` is the active one; a session of another version or questionnaire has
    none, since activation migrates only active sessions and another questionnaire's
    results stay view-only (requirements §8). The item being asked is left out while the
    session is active; an ended session's current item is the last one asked, finished
    like the rest.
    """
    if state.status not in REVISITABLE_STATUSES or (
        state.questionnaire_url,
        state.questionnaire_version,
    ) != (questionnaire.url, questionnaire.version):
        return frozenset()
    items = frozenset(
        item.id
        for item in questionnaire.items
        if item.id in state.closed
        and enablement(item, questionnaire, state.saved) is Enablement.ENABLED
    )
    if state.status is SessionStatus.ACTIVE and state.current_item is not None:
        return items - {state.current_item}
    return items


def reopen(state: SessionState, questionnaire: Questionnaire, item_id: str) -> SessionState:
    """`state` with `item_id` open and asked again; raises ItemNotRevisitable otherwise.

    The item leaves `closed` and becomes the current item; its saved values and blank
    reasons stay until a later answer replaces them. The re-ask of whatever was being
    asked is dropped, pending and count, so the item's re-asks count from the start
    (revisit spec item 2, Q21). An ended session is active again (Q97).
    """
    if item_id not in revisitable_items(state, questionnaire):
        raise ItemNotRevisitable(item_id)
    return state.model_copy(
        update={
            "closed": state.closed - {item_id},
            "current_item": item_id,
            "pending": None,
            "reask_item": None,
            "reask_count": 0,
            "status": SessionStatus.ACTIVE,
        }
    )
