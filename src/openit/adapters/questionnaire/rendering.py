"""Template environment and the sample context used to check templates at load time."""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from jinja2 import StrictUndefined
from jinja2.sandbox import SandboxedEnvironment

from openit.adapters.questionnaire.korean import hm, josa, num, num_josa
from openit.adapters.questionnaire.phrase_models import (
    ItemPhrases,
    Phrases,
    PhraseTables,
    key_matches,
)
from openit.domain.questionnaire import Field, Item, Questionnaire, ValueKind


def make_environment() -> SandboxedEnvironment:
    environment = SandboxedEnvironment(undefined=StrictUndefined, autoescape=False)
    environment.filters.update(josa=josa, num_josa=num_josa, num=num, hm=hm)
    return environment


@dataclass(frozen=True)
class TemplateItem:
    label: str
    vars: Mapping[str, str]


def sample_value(field: Field) -> bool | int | float | str | None:
    """A representative value for a field kind; None for an unusable choice list."""
    match field.kind:
        case ValueKind.BOOLEAN:
            return True
        case ValueKind.INTEGER:
            return 2
        case ValueKind.DECIMAL:
            return 2.5
        case ValueKind.CHOICE:
            return field.choices[0].code if field.choices else None


def _paired_field(field: Field, pair: str | None, questionnaire: Questionnaire) -> Field | None:
    if pair is None:
        return None
    prefix, dot, _ = field.key.rpartition(".")
    if not dot:
        return None
    try:
        return questionnaire.field(f"{prefix}.{pair}")
    except KeyError:
        return None


def sample_context(
    field: Field,
    item: Item,
    questionnaire: Questionnaire,
    phrases: Phrases,
    tables: PhraseTables,
    *,
    with_pair: bool = True,
) -> dict[str, Any]:
    """Names a template may use, filled with kind-representative samples.

    Names that exist only for some fields (`n`, `beverage`, `unit_name`) are left
    out elsewhere, so a template using them in the wrong place fails StrictUndefined.
    `values` holds the item's other fields' samples, under both the full field key
    and the segment after the last dot. With `with_pair=False` the paired value is
    None, as when the turn carries no partner, and no pair-derived `unit_name` exists.
    """
    value = sample_value(field)
    rule_pair = next(
        (rule.pair for pattern, rule in phrases.fields.items() if key_matches(pattern, field.key)),
        None,
    )
    pair_field = _paired_field(field, rule_pair, questionnaire)
    pair_value = sample_value(pair_field) if pair_field and with_pair else None
    entry = tables.items.get(item.id, ItemPhrases(topic="", question="", label=""))
    item_vars: dict[str, str] = {}
    for pattern, names in phrases.item_vars.items():
        if key_matches(pattern, item.id):
            item_vars.update(names)

    context: dict[str, Any] = {
        "value": value,
        "pair": pair_value,
        "item": TemplateItem(label=entry.label, vars=item_vars),
        "values": {},
    }
    if field.kind in (ValueKind.INTEGER, ValueKind.DECIMAL):
        context["n"] = value
    if "[" in field.key and phrases.beverages:
        context["beverage"] = next(iter(phrases.beverages.values()))
    # A unit name exists when the field's own or its pair's sampled code is a unit code.
    unit_code = next(
        (
            code
            for code in (value, pair_value if with_pair else None)
            if isinstance(code, str) and code in phrases.units
        ),
        None,
    )
    if unit_code is not None:
        context["unit_name"] = phrases.units[unit_code]
    for other in item.fields:
        if other.key != field.key:
            other_value = sample_value(other)
            context["values"][other.key] = other_value
            context["values"].setdefault(other.key.rpartition(".")[2], other_value)
    return context
