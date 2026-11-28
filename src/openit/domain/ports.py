"""Ports the domain calls out through. Implementations live in openit.adapters."""

from collections.abc import Mapping, Sequence
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from openit.domain.questionnaire import SavedValue


class ValueOut(BaseModel):
    """One value of A's output as the phrase book needs it."""

    model_config = ConfigDict(frozen=True)

    key: str
    value: SavedValue | None
    approximate: bool


class PhraseBook(Protocol):
    """B-input phrases drawn from the questionnaire's phrase data. Every method is pure.

    `saved` maps field keys to the session's saved values.
    """

    def topic(self, item_id: str) -> str: ...

    def question(self, item_id: str) -> str: ...

    def label(self, item_id: str) -> str: ...

    def known(self, values: Sequence[ValueOut], saved: Mapping[str, SavedValue]) -> str:
        """This turn's values to save as one phrase. Filtering is the caller's job."""
        ...

    def ask(
        self,
        reason: str,
        targets: Sequence[str],
        values: Sequence[ValueOut],
        saved: Mapping[str, SavedValue],
    ) -> str | None:
        """The ask phrase, or None when the phrase data cannot build one."""
        ...

    def hold(self, targets: Sequence[str], *, limit_reached: bool) -> str:
        """The hold phrase for the item of `targets[0]`.

        `targets` must not be empty: the item is found from it. A caller with no
        targets (for example LIMIT_REACHED) uses `label(item_id)` instead.
        """
        ...

    def previous(
        self, reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]
    ) -> str: ...

    def current(
        self,
        targets: Sequence[str],
        values: Sequence[ValueOut],
        saved: Mapping[str, SavedValue],
    ) -> str: ...

    def display(self, field_key: str, value: SavedValue) -> str:
        """A saved value as the questionnaire page shows it."""
        ...
