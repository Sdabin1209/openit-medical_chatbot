"""Move an active session onto a new version of the same questionnaire.

A shared pure-function module, not a node (design §9, §15 item 5). It reads and
writes nothing outside its arguments.
"""

from openit.domain.enablement import enablement
from openit.domain.progress import close_filled_items, first_open_item
from openit.domain.types import END_ITEM, Enablement, Questionnaire, SessionState, SessionStatus


def _still_applies(state: SessionState, questionnaire: Questionnaire) -> bool:
    if state.current_item is None or state.current_item == END_ITEM:
        return False
    try:
        item = questionnaire.item(state.current_item)
    except KeyError:
        return False
    return enablement(item, questionnaire, state.saved) is Enablement.ENABLED


def migrate_state(state: SessionState, questionnaire: Questionnaire, closing: str) -> SessionState:
    """`state` moved onto `questionnaire`'s version.

    Saved values, blank reasons, closed items, the last reply and the failure streak stay,
    including values of fields the new version dropped. If the current item is gone or no
    longer applies, the reask state is cleared and the item is chosen again (Q79, Q82); an
    END there ends the session with the fixed `closing` sentence.
    """
    moved = state.model_copy(update={"questionnaire_version": questionnaire.version})
    if state.current_item is None or _still_applies(state, questionnaire):
        return moved
    cleared = moved.model_copy(update={"pending": None, "reask_item": None, "reask_count": 0})
    closed = close_filled_items(cleared, questionnaire)
    next_item = first_open_item(closed, questionnaire)
    if next_item == END_ITEM:
        return closed.model_copy(
            update={
                "current_item": END_ITEM,
                "last_reply": closing,
                "status": SessionStatus.ENDED,
            }
        )
    return closed.model_copy(update={"current_item": next_item})
