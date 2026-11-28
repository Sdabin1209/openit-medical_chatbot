"""Ports the domain calls out through. Implementations live in openit.adapters."""

from collections.abc import Mapping, Sequence
from typing import Protocol

from openit.domain.questionnaire import SavedValue, ValueOut


class PhraseRenderError(Exception):
    """The phrase data could not render a phrase for the given values.

    Raised by `known`, `current`, `previous`, `display` and `hold`, and by `ask` for
    failures other than missing values. The template engine's error, a sandbox
    refusal included, is chained as `__cause__`.
    """


class PhraseBook(Protocol):
    """B-input phrases drawn from the questionnaire's phrase data. Every method is pure.

    `saved` maps field keys to the session's saved values. A phrase the data cannot
    render raises PhraseRenderError, except in `ask`, which returns None when this
    turn's values cannot fill its phrase (Q64).
    """

    def topic(self, item_id: str) -> str: ...

    def question(self, item_id: str) -> str: ...

    def label(self, item_id: str) -> str: ...

    def known(self, values: Sequence[ValueOut], saved: Mapping[str, SavedValue]) -> str:
        """This turn's values to save as one phrase. Filtering is the caller's job.

        Raises PhraseRenderError when a template cannot render.
        """
        ...

    def ask(
        self,
        reason: str,
        targets: Sequence[str],
        values: Sequence[ValueOut],
        saved: Mapping[str, SavedValue],
    ) -> str | None:
        """The ask phrase, or None when the phrase data cannot build one.

        Raises PhraseRenderError for any other render failure, a sandbox refusal
        included; the load check rejects templates that can fail that way.
        """
        ...

    def hold(self, targets: Sequence[str], *, limit_reached: bool) -> str:
        """The hold phrase for the item of `targets[0]`.

        `targets` must not be empty: the item is found from it. A caller with no
        targets (for example LIMIT_REACHED) uses `label(item_id)` instead.
        Raises PhraseRenderError when an override template cannot render.
        """
        ...

    def previous(self, reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]) -> str:
        """Saved values of `targets` as one phrase. Raises PhraseRenderError."""
        ...

    def current(
        self,
        targets: Sequence[str],
        values: Sequence[ValueOut],
        saved: Mapping[str, SavedValue],
    ) -> str:
        """This turn's values of `targets` as one phrase. Raises PhraseRenderError."""
        ...

    def display(self, field_key: str, value: SavedValue) -> str:
        """A saved value as the questionnaire page shows it. Raises PhraseRenderError."""
        ...
