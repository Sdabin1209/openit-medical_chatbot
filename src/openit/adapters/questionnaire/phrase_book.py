"""The PhraseBook that looks every phrase up in the questionnaire's phrase data.

The framework does no language work (Q80): it picks the data's string for a value
and puts a number into the string's `{value}` slot, nothing more. Only value phrases
are format strings; topic, label, question, ask, join, marker and closing are used verbatim.
"""

from collections.abc import Iterable, Mapping, Sequence

from openit.adapters.questionnaire.loader import LoadedQuestionnaire
from openit.adapters.questionnaire.phrase_models import (
    VALUE_SLOT,
    FieldPhrases,
    ItemPhrases,
    key_matches,
)
from openit.domain.ports import PhraseRenderError
from openit.domain.types import Field, SavedValue, ValueKind, ValueOut


def _number_text(number: int | float) -> str:
    """A number as text: without a decimal point when it is a whole number (3.0 -> "3"),
    else Python's `str` (2.5 -> "2.5")."""
    if isinstance(number, float) and number.is_integer():
        return str(int(number))
    return str(number)


def _without_slot(text: str) -> str:
    """A boolean or choice value phrase: a format string with no slot, so `{{` reads
    as `{`, like in a number phrase."""
    return text.format()


class DataPhraseBook:
    """PhraseBook over a loaded questionnaire; see `openit.domain.ports.PhraseBook`."""

    def __init__(self, loaded: LoadedQuestionnaire) -> None:
        self._phrases = loaded.phrases
        self._tables = loaded.tables
        self._fields: dict[str, tuple[Field, FieldPhrases]] = {}
        self._items: dict[str, str] = {}
        for item in loaded.questionnaire.items:
            for field in item.fields:
                phrases = next(
                    (
                        p
                        for pattern, p in loaded.phrases.fields.items()
                        if key_matches(pattern, field.key)
                    ),
                    None,
                )
                if phrases is None:
                    raise ValueError(f"no field phrases for {field.key}")
                self._fields[field.key] = (field, phrases)
                self._items[field.key] = item.id

    # --- item phrases ---------------------------------------------------------------

    def topic(self, item_id: str) -> str:
        return self._item_phrases(item_id).topic

    def question(self, item_id: str) -> str:
        question = self._phrases.questions.get(item_id)
        if question is None:
            raise PhraseRenderError(f"the questionnaire data has no item {item_id!r}")
        return question

    def label(self, item_id: str) -> str:
        return self._item_phrases(item_id).label

    def closing(self) -> str:
        return self._phrases.closing

    # --- field phrases --------------------------------------------------------------

    def value_phrase(self, value: ValueOut) -> str:
        self._field(value.key)
        if value.value is None:
            raise ValueError(f"{value.key} has no value to phrase")
        phrase = self._phrase(value.key, value.value)
        if value.approximate:
            phrase += self._phrases.approximate_marker
        return phrase

    def known(self, values: Sequence[ValueOut]) -> str:
        for value in values:
            self._field(value.key)
        return self._joined(self.value_phrase(v) for v in values if v.value is not None)

    def ask(self, reason: str, targets: Sequence[str]) -> str:
        texts: list[str] = []
        for target in targets:
            phrases = self._field(target)[1]
            texts.append(phrases.ask_by_reason.get(reason, phrases.ask))
        return self._joined(texts)

    def previous(self, reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]) -> str:
        compare = self._phrases.compare_items.get(reason, {})
        keys: list[str] = []
        for target in targets:
            self._field(target)
            item_id = self._items[target]
            key = target
            if item_id in compare:
                key = compare[item_id] + target.removeprefix(item_id)
                self._field(key)
            keys.append(key)
        return self._joined(self.display(key, saved[key]) for key in keys if key in saved)

    def current(self, targets: Sequence[str], values: Sequence[ValueOut]) -> str:
        this_turn = {v.key: v for v in values if v.value is not None}
        for target in targets:
            self._field(target)
        return self._joined(
            self.value_phrase(this_turn[target]) for target in targets if target in this_turn
        )

    def display(self, field_key: str, value: SavedValue) -> str:
        return self._phrase(field_key, value)

    # --- helpers --------------------------------------------------------------------

    def _item_phrases(self, item_id: str) -> ItemPhrases:
        phrases = self._tables.items.get(item_id)
        if phrases is None:
            raise PhraseRenderError(f"the questionnaire data has no item {item_id!r}")
        return phrases

    def _field(self, field_key: str) -> tuple[Field, FieldPhrases]:
        found = self._fields.get(field_key)
        if found is None:
            raise PhraseRenderError(f"the questionnaire data has no field {field_key!r}")
        return found

    def _phrase(self, field_key: str, value: SavedValue) -> str:
        """The field's value phrase without the approximate marker.

        The loader made sure the field has a phrase for every value of its kind, so
        only a value that does not fit the field fails here: TypeError for the wrong
        kind, ValueError for a code the field does not offer. Neither is Q64.
        """
        field, phrases = self._field(field_key)
        text: str | None
        match field.kind:
            case ValueKind.BOOLEAN if isinstance(value, bool):
                text = phrases.true if value else phrases.false
            case ValueKind.CHOICE if isinstance(value, str):
                if value not in {choice.code for choice in field.choices}:
                    raise ValueError(f"{field_key} offers no choice {value!r}")
                text = phrases.choices.get(value)
            case ValueKind.INTEGER | ValueKind.DECIMAL if isinstance(
                value, int | float
            ) and not isinstance(value, bool):
                if phrases.number is None:
                    raise ValueError(f"{field_key} has no number phrase; load the data first")
                return phrases.number.format(**{VALUE_SLOT: _number_text(value)})
            case _:
                raise TypeError(f"{field_key} is a {field.kind} field, not {value!r}")
        if text is None:
            raise ValueError(f"{field_key} has no phrase for {value!r}; load the data first")
        return _without_slot(text)

    def _joined(self, texts: Iterable[str]) -> str:
        return self._phrases.join.join(texts)
