"""Ports the domain calls out through. Implementations live in openit.adapters."""

from collections.abc import Mapping, Sequence
from typing import Protocol

from openit.domain.questionnaire import SavedValue, ValueOut


class PhraseRenderError(Exception):
    """The item or field is missing from the questionnaire data (Q64)."""


class PhraseBook(Protocol):
    """B-input phrases looked up in the questionnaire's phrase data. Every method is pure.

    Phrases are the data's strings as written; a number goes into its phrase's one
    `{value}` slot. Every method raises PhraseRenderError for an item or field key
    the data does not have. A value that does not fit its field is the caller's
    error, not Q64: TypeError for the wrong kind, ValueError for None or a code the
    field does not offer.
    """

    def topic(self, item_id: str) -> str: ...

    def question(self, item_id: str) -> str: ...

    def label(self, item_id: str) -> str: ...

    def value_phrase(self, value: ValueOut) -> str:
        """The field's phrase for the value, with the data's approximate marker after
        it when the value is approximate."""
        ...

    def known(self, values: Sequence[ValueOut]) -> str:
        """The value phrases in the given order, joined; values of None are skipped.
        Filtering to the values being saved is the caller's job."""
        ...

    def ask(self, reason: str, targets: Sequence[str]) -> str:
        """Each target's ask phrase for `reason`, or the field's default ask phrase,
        joined in target order."""
        ...

    def previous(self, reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]) -> str:
        """The saved values of `targets`, joined, without the approximate marker.

        When the data names a compare item for `reason` and a target's item, the
        target's item part is replaced by the compare item. Unsaved fields are skipped.
        """
        ...

    def current(self, targets: Sequence[str], values: Sequence[ValueOut]) -> str:
        """This turn's value phrases of `targets`, joined in target order; targets
        without a value this turn are skipped."""
        ...

    def display(self, field_key: str, value: SavedValue) -> str:
        """The value phrase for the questionnaire page, without the approximate marker."""
        ...
