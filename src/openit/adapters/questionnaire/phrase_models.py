"""Pydantic models for phrases.yaml and phrase-tables.yaml, and key-pattern matching."""

import re
from functools import cache

from pydantic import BaseModel, ConfigDict


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class QuestionnaireRef(_Model):
    url: str
    version: str


class ItemPhrases(_Model):
    topic: str
    question: str
    label: str


class PhraseTables(_Model):
    questionnaire: QuestionnaireRef
    items: dict[str, ItemPhrases]


class FieldRule(_Model):
    render: str
    display: str
    ask: dict[str, str] = {}
    pair: str | None = None
    pair_from_saved: bool = False
    approximate_suffix: bool = False


class AskSet(_Model):
    reasons: tuple[str, ...]
    fields: tuple[str, ...]
    text: str


class HoldOverride(_Model):
    fields: tuple[str, ...]
    text: str


class ConfirmPrevious(_Model):
    reason: str
    source: dict[str, str]
    prefix: str


class Phrases(_Model):
    questionnaire: QuestionnaireRef
    join: str
    item_prefix: str
    approximate_suffix: str
    reference_items: dict[str, tuple[str, ...]]
    item_vars: dict[str, dict[str, str]] = {}
    beverages: dict[str, str]
    units: dict[str, str]
    fields: dict[str, FieldRule]
    ask_sets: tuple[AskSet, ...] = ()
    hold_overrides: dict[str, tuple[HoldOverride, ...]] = {}
    confirm_previous: tuple[ConfirmPrevious, ...] = ()


@cache
def _compile(pattern: str) -> re.Pattern[str]:
    parts = (re.escape(part) for part in pattern.split("*"))
    return re.compile(r"[^.\[\]]+".join(parts))


def key_matches(pattern: str, key: str) -> bool:
    """True if `key` fits `pattern`, where each `*` stands for one segment
    (an item number such as D03, or a beverage code) and never spans `.`, `[` or `]`."""
    return _compile(pattern).fullmatch(key) is not None


@cache
def _compile_capturing(pattern: str) -> re.Pattern[str]:
    parts = (re.escape(part) for part in pattern.split("*"))
    return re.compile(r"([^.\[\]]+)".join(parts))


def map_key(source: str, target: str, key: str) -> str | None:
    """Rewrite `key`, which fits pattern `source`, into pattern `target` by carrying
    each `*` segment over in order; None if `key` does not fit `source`.

    `map_key("B[*].x", "A[*].x", "B[k].x")` is `"A[k].x"`.
    """
    if source.count("*") != target.count("*"):
        raise ValueError(f"patterns differ in '*' count: {source!r} -> {target!r}")
    found = _compile_capturing(source).fullmatch(key)
    if found is None:
        return None
    segments = iter(found.groups())
    return re.sub(r"\*", lambda _: next(segments), target)
