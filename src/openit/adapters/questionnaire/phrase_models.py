"""Pydantic models for phrases.yaml and phrase-tables.yaml, and key-pattern matching.

Every phrase is a plain string. Value phrases (true, false, choices, number) are read
as `str.format` strings: `{{` and `}}` are literal braces, and a number phrase holds
the one slot `{value}`. All other text (topic, label, question, ask, join, marker, closing) is
used verbatim; it may not be empty or hold `{value}`, which would reach the model
unreplaced. There are no conditions, loops or calculations (correction design §3).
"""

import re
from functools import cache
from typing import Final

from pydantic import BaseModel, ConfigDict

# The one placeholder a phrase may hold, and only in a number phrase.
VALUE_SLOT: Final = "value"
# The one placeholder of the revisit template: the item's label goes there.
LABEL_SLOT: Final = "label"


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QuestionnaireRef(_Model):
    url: str
    version: str


class ItemPhrases(_Model):
    topic: str
    label: str


class PhraseTables(_Model):
    questionnaire: QuestionnaireRef
    items: dict[str, ItemPhrases]


class FieldPhrases(_Model):
    """Value phrases by kind (boolean: true and false; choice: one per code; number:
    `number`) and ask phrases: `ask` by default, `ask_by_reason` for a reason."""

    true: str | None = None
    false: str | None = None
    choices: dict[str, str] = {}
    number: str | None = None
    ask: str
    ask_by_reason: dict[str, str] = {}


class PageBoolean(_Model):
    true: str
    false: str


class PageFieldWords(_Model):
    """Page layout of one field: the units of its blanks, or shown only when it has content."""

    split: tuple[int, ...] | None = None
    hidden_when_empty: bool = False


class PagePhrases(_Model):
    """The page section of phrases.yaml: the words the web page shows."""

    boolean: PageBoolean
    blank_reasons: dict[str, str]
    not_applicable: str
    parent_unanswered: str
    # Field key -> its page layout.
    fields: dict[str, PageFieldWords] = {}


class Phrases(_Model):
    questionnaire: QuestionnaireRef
    join: str
    approximate_marker: str
    # The fixed sentence the counselor says when the questionnaire ends.
    closing: str
    # What the patient is taken to say when they revisit an item: one `{label}` slot
    # takes the item's label; all other text is used verbatim.
    revisit_utterance: str
    # Item ID -> the official form's sentence.
    questions: dict[str, str]
    reference_items: dict[str, tuple[str, ...]]
    # Reason -> {target item -> compare item}, for `previous`.
    compare_items: dict[str, dict[str, str]]
    # Field key or pattern (`*` is one segment) -> phrases; each field fits exactly one.
    fields: dict[str, FieldPhrases]
    # Absent in content that predates the page; activation requires it.
    page: PagePhrases | None = None


@cache
def _compile(pattern: str) -> re.Pattern[str]:
    parts = (re.escape(part) for part in pattern.split("*"))
    return re.compile(r"[^.\[\]]+".join(parts))


def key_matches(pattern: str, key: str) -> bool:
    """True if `key` fits `pattern`, where each `*` stands for one segment
    (an item number such as D03, or a beverage code) and never spans `.`, `[` or `]`."""
    return _compile(pattern).fullmatch(key) is not None
