"""Questionnaire types the framework reads. Questionnaire content lives in data, not here."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

SavedValue = bool | int | float | str
# A saved-value map is Mapping[str, SavedValue]: field key -> value.


class ValueKind(StrEnum):
    BOOLEAN = "boolean"
    INTEGER = "integer"
    DECIMAL = "decimal"
    CHOICE = "choice"


class Operator(StrEnum):
    EQ = "="
    NE = "!="
    GT = ">"


class EnableBehavior(StrEnum):
    ALL = "all"
    ANY = "any"


class Enablement(StrEnum):
    ENABLED = "enabled"
    NOT_APPLICABLE = "not_applicable"
    PARENT_UNANSWERED = "parent_unanswered"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class Choice(_Frozen):
    code: str
    display: str


class Field(_Frozen):
    key: str
    kind: ValueKind
    text: str
    choices: tuple[Choice, ...] = ()


class EnableCondition(_Frozen):
    field_key: str
    operator: Operator
    value: bool | int | float | str


class Item(_Frozen):
    id: str
    prefix: str
    text: str
    section: str
    fields: tuple[Field, ...]
    conditions: tuple[EnableCondition, ...] = ()
    behavior: EnableBehavior = EnableBehavior.ALL
    # Items whose saved values A's state shows beside this item's (design §8).
    references: tuple[str, ...] = ()


class ValueOut(_Frozen):
    """One value of A's output as the phrase book needs it."""

    key: str
    value: SavedValue | None
    approximate: bool


class Questionnaire(_Frozen):
    url: str
    version: str
    title: str
    items: tuple[Item, ...]

    def item(self, item_id: str) -> Item:
        for item in self.items:
            if item.id == item_id:
                return item
        raise KeyError(item_id)

    def field(self, field_key: str) -> Field:
        for item in self.items:
            for field in item.fields:
                if field.key == field_key:
                    return field
        raise KeyError(field_key)

    def item_of(self, field_key: str) -> Item:
        for item in self.items:
            if any(field.key == field_key for field in item.fields):
                return item
        raise KeyError(field_key)

    def index(self, item_id: str) -> int:
        for position, item in enumerate(self.items):
            if item.id == item_id:
                return position
        raise KeyError(item_id)
