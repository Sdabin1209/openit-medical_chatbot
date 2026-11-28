"""Test-side stand-in for the phase-2 rules around the PhraseBook.

The phrase book renders phrases; which item, which values and which carried-over ask
it is given is phase 2's job (docs/research/b-input-phrase-rules.md):
- the topic item: targets[0], else values[0], else question_id (§2);
- `known`: this turn's save=true values; always "" for CONFIRM (§3.1);
- `ask`, `previous`, `current` for REASK and CONFIRM (§4, §6), and `hold` for HOLD and
  SKIP (§5);
- the REDIRECT carry-over that A's input shows (§6): a field of the current item still
  pending in `state` (MISSING or UNCLEAR) is re-asked with its per-field ask; a current
  item with only saved fields means the last turn was a CONFIRM, whose ask is the
  conflict ask. That CONFIRM's previous and current are not in A's input, so they are
  not built here (`is_confirm_redirect` names those rows).

Phase 2 moves these rules into a domain module; this helper lets the phrase data be
checked against every training pair until then. Field keys are read with the training
data's key shape (`item.field`, `Q1.D01.field`, `item[beverage].field`).
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any, Final

from openit.domain.ports import PhraseBook, ValueOut
from openit.domain.questionnaire import SavedValue

ANSWERED: Final = "ANSWERED"
APPROXIMATE: Final = "approximate"
CONFLICT_REASON: Final = "CONFLICT_WITH_PREVIOUS"
# State status of a pending field -> a reason whose ask is the per-field ask (§4.1, §11).
PENDING_REASONS: Final[Mapping[str, str]] = {"MISSING": "MISSING", "UNCLEAR": "UNCLEAR_TARGET"}

_BRACKETS = re.compile(r"\[[^\]]*\]")


def field_item(key: str) -> str:
    """Item of a field key. Q1 and Q2 items have two segments (`Q1.D01.diagnosed`)."""
    parts = _BRACKETS.sub("", key).split(".")
    return ".".join(parts[:2]) if len(parts) >= 3 else parts[0]


def topic_item(a_output: Mapping[str, Any], question_id: str) -> str:
    targets = a_output.get("targets") or []
    if targets:
        return field_item(targets[0])
    values = a_output.get("values") or []
    if values:
        return field_item(values[0]["key"])
    return question_id


def saved_values(a_input: Mapping[str, Any]) -> dict[str, SavedValue]:
    """The session's saved values: the ANSWERED entries of A's state."""
    return {
        key: entry["value"]
        for key, entry in a_input["state"].items()
        if entry["status"] == ANSWERED and entry["value"] is not None
    }


def _value_outs(values: Sequence[Mapping[str, Any]], *, saved_only: bool) -> list[ValueOut]:
    return [
        ValueOut(key=v["key"], value=v["value"], approximate=v["precision"] == APPROXIMATE)
        for v in values
        if v["save"] or not saved_only
    ]


def _current_item_state(a_input: Mapping[str, Any]) -> dict[str, str]:
    """Field key -> status for the state entries of the current item."""
    question_id = a_input["question_id"]
    return {
        key: entry["status"]
        for key, entry in a_input["state"].items()
        if field_item(key) == question_id
    }


def is_confirm_redirect(a_input: Mapping[str, Any], a_output: Mapping[str, Any]) -> bool:
    """A REDIRECT after a CONFIRM: the current item is in state with saved values only."""
    current = _current_item_state(a_input)
    return (
        a_output["action"] == "REDIRECT"
        and bool(current)
        and all(status == ANSWERED for status in current.values())
    )


def _put_ask(fields: dict[str, str], ask: str | None) -> None:
    # An ask the phrase data cannot build (None) leaves the key out, so it shows as a
    # difference instead of passing silently.
    if ask is not None:
        fields["ask"] = ask


def expected_phrase_fields(
    a_input: Mapping[str, Any], a_output: Mapping[str, Any], book: PhraseBook
) -> dict[str, str]:
    """The B input's topic, known, ask, hold, previous and current for one A pair;
    only the keys the B input has."""
    action = a_output["action"]
    reason = a_output.get("reason", "")
    targets: list[str] = list(a_output.get("targets") or [])
    values = a_output.get("values") or []
    saved = saved_values(a_input)
    to_save = _value_outs(values, saved_only=True)
    item = topic_item(a_output, a_input["question_id"])

    fields = {
        "topic": book.topic(item),
        "known": "" if action == "CONFIRM" else book.known(to_save, saved),
    }
    if action in ("REASK", "CONFIRM"):
        _put_ask(fields, book.ask(reason, targets, to_save, saved))
    if action == "CONFIRM":
        fields["previous"] = book.previous(reason, targets, saved)
        fields["current"] = book.current(targets, _value_outs(values, saved_only=False), saved)
    if action in ("HOLD", "SKIP"):
        fields["hold"] = book.hold(targets, limit_reached=False) if targets else book.label(item)
    if action == "REDIRECT":
        current = _current_item_state(a_input)
        pending = [key for key, status in current.items() if status != ANSWERED]
        if pending:
            statuses = {current[key] for key in pending}
            pending_reason = PENDING_REASONS[statuses.pop()] if len(statuses) == 1 else ""
            _put_ask(fields, book.ask(pending_reason, pending, [], saved))
        elif current:
            _put_ask(fields, book.ask(CONFLICT_REASON, list(current), [], saved))
    return fields
