"""Template environment, the template context, and the Jinja2 PhraseBook.

The same context builder serves the load-time sample render and the runtime render,
so a template that passes the load check finds the same names at runtime.
"""

import dataclasses
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from itertools import product
from typing import TYPE_CHECKING, Any

from jinja2 import StrictUndefined, Template, TemplateError, UndefinedError
from jinja2.sandbox import SandboxedEnvironment

from openit.adapters.questionnaire.korean import hm, josa, num, num_josa
from openit.adapters.questionnaire.phrase_models import (
    FieldRule,
    ItemPhrases,
    Phrases,
    PhraseTables,
    key_matches,
    map_key,
)
from openit.domain.ports import PhraseRenderError
from openit.domain.questionnaire import (
    Field,
    Item,
    Questionnaire,
    SavedValue,
    ValueKind,
    ValueOut,
)

if TYPE_CHECKING:
    from openit.adapters.questionnaire.loader import LoadedQuestionnaire

_NUMERIC = (ValueKind.INTEGER, ValueKind.DECIMAL)
_BEVERAGE_CODE = re.compile(r"\[([^.\[\]]+)\]")


def make_environment() -> SandboxedEnvironment:
    environment = SandboxedEnvironment(undefined=StrictUndefined, autoescape=False)
    environment.filters.update(josa=josa, num_josa=num_josa, num=num, hm=hm)
    return environment


@dataclass(frozen=True)
class TemplateItem:
    label: str
    vars: Mapping[str, str]


# The attributes a template may read from `item`.
TEMPLATE_ITEM_ATTRIBUTES = frozenset(f.name for f in dataclasses.fields(TemplateItem))


def sample_values(field: Field) -> tuple[SavedValue, ...]:
    """Values of the field's kind that a load check renders, representative first:
    both booleans, every choice code, and 0, 0.5, an integer and x.5 where the kind
    allows them."""
    match field.kind:
        case ValueKind.BOOLEAN:
            return (True, False)
        case ValueKind.INTEGER:
            return (2, 0)
        case ValueKind.DECIMAL:
            return (2.5, 0, 0.5, 3)
        case ValueKind.CHOICE:
            return tuple(choice.code for choice in field.choices)


def field_rule(phrases: Phrases, field_key: str) -> FieldRule | None:
    return next(
        (rule for pattern, rule in phrases.fields.items() if key_matches(pattern, field_key)),
        None,
    )


def partner_key(field_key: str, rule: FieldRule | None, questionnaire: Questionnaire) -> str | None:
    """Key of the field merged into this field's phrase: the rule's `pair` name in
    the same group (`A[k].x` with pair `y` -> `A[k].y`), if it exists."""
    if rule is None or rule.pair is None:
        return None
    group, dot, _ = field_key.rpartition(".")
    if not dot:
        return None
    key = f"{group}.{rule.pair}"
    try:
        questionnaire.field(key)
    except KeyError:
        return None
    return key


def _group(field_key: str) -> str:
    return field_key.rpartition(".")[0]


def _other_values(
    field: Field, item: Item, others: Mapping[str, SavedValue | None]
) -> dict[str, Any]:
    """Every other field of the item, under the full key and the last segment; None
    where `others` has no value.

    The field's own group comes first, so `values.x` beside `A[k].y`
    is `A[k].x` even when other beverage groups are present.
    """
    keys = [f.key for f in item.fields if f.key != field.key]
    keys.sort(key=lambda key: _group(key) != _group(field.key))
    result: dict[str, Any] = {}
    for key in keys:
        result[key] = others.get(key)
        result.setdefault(key.rpartition(".")[2], others.get(key))
    return result


def template_context(
    field: Field,
    item: Item,
    phrases: Phrases,
    tables: PhraseTables,
    *,
    value: SavedValue | None,
    pair: SavedValue | None,
    approximate: bool,
    others: Mapping[str, SavedValue | None],
) -> dict[str, Any]:
    """Names a template may use.

    Which names exist depends only on the field and on whether a pair is present, never
    on whether this turn carries a value, so the load check sees the same names as a
    runtime render. Names that exist only for some fields are left out elsewhere, so a
    template using them in the wrong place fails StrictUndefined:
    - `n` for numeric fields (the value, possibly None),
    - `beverage` for fields keyed by a known beverage code,
    - `unit_name` for fields with unit codes among their choices, and wherever the pair
      is a unit code; None when neither value nor pair is a unit code.
    `values` holds every other field of the item, None where it has no value.
    `approximate` says whether the phrase should read as approximate.
    """
    entry = tables.items.get(item.id, ItemPhrases(topic="", question="", label=""))
    item_vars: dict[str, str] = {}
    for pattern, names in phrases.item_vars.items():
        if key_matches(pattern, item.id):
            item_vars.update(names)

    context: dict[str, Any] = {
        "value": value,
        "pair": pair,
        "approximate": approximate,
        "item": TemplateItem(label=entry.label, vars=item_vars),
        "values": _other_values(field, item, others),
    }
    if field.kind in _NUMERIC:
        context["n"] = value
    code = _BEVERAGE_CODE.search(field.key)
    if code is not None and code.group(1) in phrases.beverages:
        context["beverage"] = phrases.beverages[code.group(1)]
    unit_code = next(
        (code for code in (value, pair) if isinstance(code, str) and code in phrases.units),
        None,
    )
    if unit_code is not None:
        context["unit_name"] = phrases.units[unit_code]
    elif any(choice.code in phrases.units for choice in field.choices):
        context["unit_name"] = None
    return context


class TemplateRole(Enum):
    """How the runtime renders a template, which decides the contexts it can meet."""

    RENDER = "render"  # known, current, previous: the value is present
    DISPLAY = "display"  # display: the value alone
    ASK = "ask"  # ask and ask sets: the value may be absent
    HOLD = "hold"  # hold overrides: no value


@dataclass(frozen=True)
class SamplePoint:
    context: dict[str, Any]
    # Every other field the context can carry (pair and values) has a value.
    complete: bool
    description: str


def sample_points(
    field: Field,
    item: Item,
    questionnaire: Questionnaire,
    phrases: Phrases,
    tables: PhraseTables,
    role: TemplateRole,
) -> list[SamplePoint]:
    """The template contexts a load check renders for `field` in `role`.

    Every combination the runtime can pass for the role: each sample value (and None
    where the role allows an absent value), each sample of the paired field and None,
    both ways of `approximate`, and the item's other values present and absent.
    """
    samples = sample_values(field)
    partner = partner_key(field.key, field_rule(phrases, field.key), questionnaire)
    partner_samples = sample_values(questionnaire.field(partner)) if partner else ()
    present = {
        other.key: next(iter(sample_values(other)), None)
        for other in item.fields
        if other.key != field.key
    }
    value_axis: tuple[SavedValue | None, ...]
    pair_axis: tuple[SavedValue | None, ...] = (*partner_samples, None)
    approximate_axis: tuple[bool, ...] = (False, True)
    others_axis: tuple[Mapping[str, SavedValue | None], ...] = (present, {}) if present else ({},)
    match role:
        case TemplateRole.RENDER:
            value_axis = samples
        case TemplateRole.ASK:
            value_axis = (None, *samples)
        case TemplateRole.DISPLAY:
            value_axis, pair_axis, approximate_axis, others_axis = samples, (None,), (False,), ({},)
        case TemplateRole.HOLD:
            value_axis, pair_axis, approximate_axis, others_axis = (None,), (None,), (False,), ({},)
    points: list[SamplePoint] = []
    for value, pair, approximate, others in product(
        value_axis, pair_axis, approximate_axis, others_axis
    ):
        context = template_context(
            field,
            item,
            phrases,
            tables,
            value=value,
            pair=pair,
            approximate=approximate,
            others=others,
        )
        complete = (pair is not None or partner is None) and others is others_axis[0]
        description = (
            f"value={value!r}, pair={pair!r}, approximate={approximate}, "
            f"values={'있음' if others else '없음'}"
        )
        points.append(SamplePoint(context, complete, description))
    return points


def _same_fields(patterns: Sequence[str], keys: Sequence[str]) -> bool:
    """True if every key fits a pattern and every pattern fits a key."""
    return all(any(key_matches(p, k) for p in patterns) for k in keys) and all(
        any(key_matches(p, k) for k in keys) for p in patterns
    )


@dataclass(frozen=True)
class _Phrase:
    key: str
    text: str
    context: dict[str, Any]


# What a template render raises: the engine's errors, and errors of filters and
# operators applied to unsuitable values (num(None), None + 1, ...).
_RENDER_ERRORS = (TemplateError, TypeError, ValueError, ArithmeticError)
# Render failures that make an ask unbuildable (Q64) rather than an error.
UNBUILDABLE_ERRORS = (UndefinedError, TypeError, ValueError)


class JinjaPhraseBook:
    """PhraseBook drawing every phrase from the questionnaire's phrase data.

    Render failures raise PhraseRenderError with the engine's error as its cause.
    """

    def __init__(self, loaded: "LoadedQuestionnaire") -> None:
        self._questionnaire = loaded.questionnaire
        self._phrases = loaded.phrases
        self._tables = loaded.tables
        self._environment = make_environment()
        self._templates: dict[str, Template] = {}
        self._rules: dict[str, FieldRule] = {}
        self._partners: dict[str, str | None] = {}
        for item in self._questionnaire.items:
            for field in item.fields:
                rule = field_rule(self._phrases, field.key)
                if rule is None:
                    raise ValueError(f"no field rule for {field.key}")
                self._rules[field.key] = rule
                self._partners[field.key] = partner_key(field.key, rule, self._questionnaire)

    # --- item phrases ---------------------------------------------------------------

    def topic(self, item_id: str) -> str:
        return self._tables.items[item_id].topic

    def question(self, item_id: str) -> str:
        return self._tables.items[item_id].question

    def label(self, item_id: str) -> str:
        return self._tables.items[item_id].label

    # --- field phrases --------------------------------------------------------------

    def known(self, values: Sequence[ValueOut], saved: Mapping[str, SavedValue]) -> str:
        turn = {v.key: v for v in values if v.value is not None}
        this_turn = {key: v.value for key, v in turn.items() if v.value is not None}
        phrases: list[_Phrase] = []
        last_item: str | None = None
        for key, partner in self._merged(list(turn)):
            rule = self._rules[key]
            pair: SavedValue | None = None
            if partner is not None:
                pair = this_turn.get(partner)
                if pair is None and rule.pair_from_saved:
                    pair = saved.get(partner)
            merged = [turn[key]] + ([turn[partner]] if partner in turn else [])
            approximate = any(v.approximate for v in merged)
            phrase = self._field_phrase(key, this_turn[key], pair, approximate, this_turn)
            if any(v.approximate and self._rules[v.key].approximate_suffix for v in merged):
                phrase = self._extended(phrase, suffix=self._phrases.approximate_suffix)
            item_id = self._questionnaire.item_of(key).id
            if last_item is not None and item_id != last_item:
                phrase = self._extended(phrase, prefix=self._phrases.item_prefix)
            last_item = item_id
            phrases.append(phrase)
        return self._joined(phrases)

    def ask(
        self,
        reason: str,
        targets: Sequence[str],
        values: Sequence[ValueOut],
        saved: Mapping[str, SavedValue],
    ) -> str | None:
        if not targets:
            return None
        this_turn = {v.key: v.value for v in values if v.value is not None}
        approximate = {v.key for v in values if v.approximate}
        for ask_set in self._phrases.ask_sets:
            if reason in ask_set.reasons and _same_fields(ask_set.fields, targets):
                context = self._ask_context(targets[0], this_turn, approximate, saved)
                return self._render_ask(ask_set.text, context)
        phrases: list[_Phrase] = []
        for target in targets:
            text = next(
                (
                    text
                    for reasons, text in self._rules[target].ask.items()
                    if reason in reasons.split("|")
                ),
                None,
            )
            if text is None:
                return None
            context = self._ask_context(target, this_turn, approximate, saved)
            rendered = self._render_ask(text, context)
            if rendered is None:
                return None
            phrases.append(_Phrase(target, rendered, context))
        return self._joined(phrases)

    def hold(self, targets: Sequence[str], *, limit_reached: bool) -> str:
        if not targets:
            raise ValueError("hold needs at least one target to find its item")
        item_id = self._questionnaire.item_of(targets[0]).id
        if not limit_reached:
            for override in self._phrases.hold_overrides.get(item_id, ()):
                if _same_fields(override.fields, targets):
                    context = self._context(targets[0], None, None, False, {})
                    return self._render(override.text, context)
        return self.label(item_id)

    def previous(self, reason: str, targets: Sequence[str], saved: Mapping[str, SavedValue]) -> str:
        confirm = next((c for c in self._phrases.confirm_previous if c.reason == reason), None)
        drawn: list[str] = []
        mapped: set[str] = set()
        for target in targets:
            key = target
            if confirm is not None:
                for source, compared in confirm.source.items():
                    found = map_key(source, compared, target)
                    if found is not None:
                        key = found
                        mapped.add(key)
                        break
            if key in saved and key not in drawn:
                drawn.append(key)
        phrases: list[_Phrase] = []
        for key, partner in self._merged(drawn):
            pair = saved.get(partner) if partner is not None else None
            phrase = self._field_phrase(key, saved[key], pair, False, saved)
            if confirm is not None and key in mapped:
                phrase = self._extended(phrase, prefix=confirm.prefix)
            phrases.append(phrase)
        return self._joined(phrases)

    def current(
        self,
        targets: Sequence[str],
        values: Sequence[ValueOut],
        saved: Mapping[str, SavedValue],
    ) -> str:
        this_turn = {v.key: v.value for v in values if v.value is not None}
        drawn = [target for target in dict.fromkeys(targets) if target in this_turn]
        phrases: list[_Phrase] = []
        for key, partner in self._merged(drawn):
            pair: SavedValue | None = None
            if partner is not None:
                pair = this_turn.get(partner, saved.get(partner))
            phrases.append(self._field_phrase(key, this_turn[key], pair, False, this_turn))
        return self._joined(phrases)

    def display(self, field_key: str, value: SavedValue) -> str:
        context = self._context(field_key, value, None, False, {})
        return self._render(self._rules[field_key].display, context)

    # --- helpers --------------------------------------------------------------------

    def _merged(self, keys: Sequence[str]) -> list[tuple[str, str | None]]:
        """Keys in order with their partner; a partner whose owner is also among
        `keys` is dropped, since the owner's phrase carries it."""
        present = set(keys)
        absorbed = {
            partner
            for key in keys
            if (partner := self._partners[key]) is not None and partner in present
        }
        return [(key, self._partners[key]) for key in keys if key not in absorbed]

    def _context(
        self,
        field_key: str,
        value: SavedValue | None,
        pair: SavedValue | None,
        approximate: bool,
        others: Mapping[str, SavedValue],
    ) -> dict[str, Any]:
        field = self._questionnaire.field(field_key)
        item = self._questionnaire.item_of(field_key)
        return template_context(
            field,
            item,
            self._phrases,
            self._tables,
            value=value,
            pair=pair,
            approximate=approximate,
            others=others,
        )

    def _ask_context(
        self,
        target: str,
        this_turn: Mapping[str, SavedValue],
        approximate: set[str],
        saved: Mapping[str, SavedValue],
    ) -> dict[str, Any]:
        partner = self._partners[target]
        pair: SavedValue | None = None
        if partner is not None:
            pair = this_turn.get(partner)
            if pair is None and self._rules[target].pair_from_saved:
                pair = saved.get(partner)
        return self._context(target, this_turn.get(target), pair, target in approximate, this_turn)

    def _field_phrase(
        self,
        key: str,
        value: SavedValue,
        pair: SavedValue | None,
        approximate: bool,
        others: Mapping[str, SavedValue],
    ) -> _Phrase:
        context = self._context(key, value, pair, approximate, others)
        return _Phrase(key, self._render(self._rules[key].render, context), context)

    def _extended(self, phrase: _Phrase, *, prefix: str = "", suffix: str = "") -> _Phrase:
        text = (
            self._render(prefix, phrase.context)
            + phrase.text
            + self._render(suffix, phrase.context)
        )
        return _Phrase(phrase.key, text, phrase.context)

    def _joined(self, phrases: Sequence[_Phrase]) -> str:
        if not phrases:
            return ""
        parts = [phrases[0].text]
        for phrase in phrases[1:]:
            parts.append(self._render(self._phrases.join, phrase.context))
            parts.append(phrase.text)
        return "".join(parts)

    def _render_ask(self, text: str, context: Mapping[str, Any]) -> str | None:
        """An ask template rendered, or None when this turn's data cannot fill it.

        Q64: an ask the phrase data cannot build is the caller's logged error, not a
        crash. A SecurityError still raises: a sandbox escape is never "unbuildable".
        """
        try:
            return self._render(text, context)
        except PhraseRenderError as error:
            if isinstance(error.__cause__, UNBUILDABLE_ERRORS):
                return None
            raise

    def _render(self, text: str, context: Mapping[str, Any]) -> str:
        try:
            template = self._templates.get(text)
            if template is None:
                template = self._environment.from_string(text)
                self._templates[text] = template
            return template.render(context)
        except _RENDER_ERRORS as error:
            raise PhraseRenderError(
                f"cannot render {text!r}: {type(error).__name__}: {error}"
            ) from error
