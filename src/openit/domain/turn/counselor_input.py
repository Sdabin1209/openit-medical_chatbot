"""Counselor (B) input: the training shape, filled from the phrase book and A's output.

The keys follow the training data's B input forms (design 6.6). Every string comes from
the PhraseBook or from A's output as given (Q80); nothing here reads what it means.
"""

from collections.abc import Sequence
from typing import Final

from langgraph.runtime import Runtime
from pydantic import BaseModel, ConfigDict

from openit.domain.ports import PhraseBook, PhraseRenderError, Ports
from openit.domain.turn.apply_values import values_to_save
from openit.domain.turn.next_item import END_ITEM, first_open_item
from openit.domain.types import (
    REASKING_ACTIONS,
    Action,
    AOutput,
    AValue,
    PendingReask,
    Questionnaire,
    SessionState,
    ValueOut,
)

# B-only action of the first turn (requirements §4, Q76).
START_ACTION: Final = "START"
# A limit skip goes to B as the training data's SKIP with reason LIMIT_REACHED (Q21).
LIMIT_ACTION: Final = Action.SKIP.value
LIMIT_REASON: Final = "LIMIT_REACHED"
# A's precision code for an approximate value; the phrase book marks it.
APPROXIMATE: Final = "approximate"
# The status of a target A gave no value for (the A system prompt's status vocabulary).
MISSING: Final = "MISSING"

_SAME: Final = "SAME"
_NEXT: Final = "NEXT"
_ASKING_AGAIN = REASKING_ACTIONS | {Action.REDIRECT}
_HOLDING = frozenset({Action.HOLD, Action.SKIP})


class CounselorInputIn(BaseModel):
    """The turn-start `session`, and on a normal turn what the earlier nodes wrote.

    The first turn (`session.last_reply` is None) has only `session` (design §5).
    """

    model_config = ConfigDict(frozen=True)

    session: SessionState
    utterance: str | None = None
    updated_session: SessionState | None = None
    a_output: AOutput | None = None
    reask_item: str | None = None
    limit_skip: bool | None = None
    next_item_id: str | None = None


class CounselorInputOut(BaseModel):
    """`b_input` is None when the fixed closing sentence is the reply and B is not called."""

    model_config = ConfigDict(frozen=True)

    updated_session: SessionState
    b_input: dict[str, object] | None
    reply: str | None = None


def build_start_input(first_item: str, book: PhraseBook) -> dict[str, object]:
    """B's START input: the greeting turn asks the first item (requirements §4, Q76)."""
    return {
        "action": START_ACTION,
        "topic": book.topic(first_item),
        "next": _next(first_item, same=False, book=book),
    }


def build_b_input(
    turn_start: SessionState,
    output: AOutput,
    saved_now: Sequence[AValue],
    next_item: str,
    limit_skip: bool,
    skipped_item: str | None,
    utterance: str,
    book: PhraseBook,
    questionnaire: Questionnaire,
) -> tuple[dict[str, object], PendingReask | None]:
    """B's input for a normal turn and the pending re-ask the turn leaves (design 6.3, 6.6).

    The pending re-ask is new for a REASK or CONFIRM, kept as it was for a REDIRECT,
    and None otherwise, a limit skip included. Raises PhraseRenderError when the data
    has no item or field for a key (Q64).
    """
    reason = output.reason or ""
    targets = output.targets or ()
    topic_item = _topic_item(turn_start, output, saved_now, questionnaire)
    b_input: dict[str, object] = {
        "known": book.known([_value_out(value) for value in saved_now]),
        "next": _next(next_item, same=not limit_skip and output.action in _ASKING_AGAIN, book=book),
        "topic": book.topic(topic_item),
        "user_utterance": utterance,
    }

    if limit_skip:
        if skipped_item is None:
            raise ValueError("a limit skip needs the skipped item")
        # Design 10.4: the LIMIT form carries no saved value in `known` (Q21).
        b_input.update(
            action=LIMIT_ACTION, hold=book.label(skipped_item), known="", reason=LIMIT_REASON
        )
        return b_input, None

    b_input["action"] = output.action.value
    if output.action in _HOLDING:
        b_input.update(hold=book.label(topic_item), reason=reason)
        return b_input, None
    if output.action is Action.REDIRECT:
        b_input["reason"] = reason
        if output.note is not None:
            b_input["note"] = output.note
        pending = turn_start.pending
        if pending is not None and pending.item_id == next_item:
            b_input["ask"] = pending.ask
            if pending.previous is not None:
                b_input["previous"] = pending.previous
            if pending.current is not None:
                b_input["current"] = pending.current
        return b_input, pending
    if output.action not in REASKING_ACTIONS:  # NEXT, CORRECT
        return b_input, None

    ask = book.ask(reason, targets)
    b_input.update(ask=ask, reason=reason)
    previous = current = None
    if output.action is Action.CONFIRM:
        previous = book.previous(reason, targets, turn_start.saved)
        current = book.current(targets, [_value_out(v) for v in output.values])
        # Design 10.4: CONFIRM carries the values in previous and current, not `known`.
        b_input.update(known="", previous=previous, current=current)
    fields = {target: _status_of(target, output.values) for target in targets}
    pending = PendingReask(
        item_id=next_item, fields=fields, ask=ask, previous=previous, current=current
    )
    return b_input, pending


def _next(item_id: str, *, same: bool, book: PhraseBook) -> dict[str, object]:
    if item_id == END_ITEM:
        return {"type": "END"}
    return {
        "question_id": item_id,
        "text": book.question(item_id),
        "type": _SAME if same else _NEXT,
    }


def _topic_item(
    turn_start: SessionState,
    output: AOutput,
    saved_now: Sequence[AValue],
    questionnaire: Questionnaire,
) -> str:
    """The first target's item, else the first saved value's item, else the turn-start
    `current_item` (design 6.6, 10.10). The item comes from the key, not its meaning."""
    if output.targets:
        return _item_of(output.targets[0], questionnaire)
    if saved_now:
        return _item_of(saved_now[0].key, questionnaire)
    if turn_start.current_item is None:
        raise ValueError("B's input needs the turn-start current_item")
    return turn_start.current_item


def _item_of(field_key: str, questionnaire: Questionnaire) -> str:
    try:
        return questionnaire.item_of(field_key).id
    except KeyError:
        raise PhraseRenderError(f"the questionnaire data has no field {field_key!r}") from None


def _value_out(value: AValue) -> ValueOut:
    return ValueOut(key=value.key, value=value.value, approximate=value.precision == APPROXIMATE)


def _status_of(target: str, values: Sequence[AValue]) -> str:
    """The status A gave the target's value, or MISSING when A gave it none."""
    return next((value.status for value in values if value.key == target), MISSING)


def counselor_input_node(state: CounselorInputIn, runtime: Runtime[Ports]) -> CounselorInputOut:
    book = runtime.context.phrase_book
    questionnaire = runtime.context.questionnaire
    session = state.session
    if session.last_reply is None:
        first_item = first_open_item(session, questionnaire)
        return CounselorInputOut(
            updated_session=session.model_copy(update={"current_item": first_item}),
            b_input=build_start_input(first_item, book),
        )

    if (
        state.updated_session is None
        or state.a_output is None
        or state.limit_skip is None
        or state.next_item_id is None
        or state.utterance is None
    ):
        raise ValueError("a normal turn needs the earlier nodes' results and the utterance")
    updated = state.updated_session
    if state.limit_skip and state.next_item_id == END_ITEM:
        # Requirements §4: after a limit skip to END, the service's closing ends it, not B.
        return CounselorInputOut(
            updated_session=updated.model_copy(update={"pending": None}),
            b_input=None,
            reply=book.closing(),
        )
    b_input, pending = build_b_input(
        session,
        state.a_output,
        values_to_save(state.a_output),
        state.next_item_id,
        state.limit_skip,
        state.reask_item if state.limit_skip else None,
        state.utterance,
        book,
        questionnaire,
    )
    return CounselorInputOut(
        updated_session=updated.model_copy(update={"pending": pending}), b_input=b_input
    )
