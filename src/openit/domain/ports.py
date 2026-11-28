"""Ports the domain calls out through. Implementations live in openit.adapters."""

from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from openit.domain.types import (
    AInput,
    AOutput,
    FailureKind,
    ModelErrorRecord,
    Questionnaire,
    SavedValue,
    ValueOut,
)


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

    def closing(self) -> str:
        """The data's fixed closing sentence, as written."""
        ...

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


class InterpreterError(Exception):
    """A's call failed. `kind` is FORMAT_VIOLATION, SERVER_ERROR or NO_RESPONSE.

    `raw` is the model's output when there was one. `records` carries the
    model-error records for format violations that interpret_with_retry already retried.
    """

    def __init__(
        self,
        kind: FailureKind,
        raw: str | None = None,
        records: tuple[ModelErrorRecord, ...] = (),
    ) -> None:
        super().__init__(kind.value)
        self.kind = kind
        self.raw = raw
        self.records = records


class Interpreter(Protocol):
    async def interpret(self, a_input: AInput) -> tuple[AOutput, str]:
        """A's parsed output and the original output string."""
        ...


class CounselorError(Exception):
    """B's call failed. `kind` is SERVER_ERROR, NO_RESPONSE or TRUNCATED from the adapter,
    or TIMEOUT_AFTER_FIRST_TOKEN from an adapter-layer wrapper around the port, which
    the composition root (interfaces) wraps around the adapter and which measures the
    30 s budget after the first token (engine design 10.1, phase 3 design 11.4)."""

    def __init__(self, kind: FailureKind) -> None:
        super().__init__(kind.value)
        self.kind = kind


class Counselor(Protocol):
    def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        """B's reply as text chunks; raises CounselorError on failure.

        The composition root (interfaces) wraps the port in an adapter-layer wrapper to
        time the stream after its first chunk; the wrapper raises
        CounselorError(TIMEOUT_AFTER_FIRST_TOKEN) when that budget runs out.
        """
        ...


@dataclass(frozen=True)
class Ports:
    interpreter: Interpreter
    counselor: Counselor
    phrase_book: PhraseBook
    questionnaire: Questionnaire
