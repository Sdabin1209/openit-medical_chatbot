"""Questionnaire types the framework reads. Questionnaire content lives in data, not here."""

from datetime import datetime
from enum import StrEnum
from typing import Final, NewType
from uuid import UUID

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
    # The subgroup the field sits in (e.g. `Q7_1[soju]`, with its label as `group_text`), if any.
    group_id: str | None = None
    group_text: str | None = None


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


class SectionEntry(_Frozen):
    """One entry of a section, in order: a note (text) or an item (its ID)."""

    note: str | None = None
    item_id: str | None = None


class Section(_Frozen):
    id: str
    title: str
    entries: tuple[SectionEntry, ...]


class PageWords(_Frozen):
    """The words and layout rules the web page takes from the questionnaire data."""

    boolean_true: str
    boolean_false: str
    # Blank reason -> the word shown for a blank field.
    blank_reasons: dict[str, str]
    not_applicable: str
    parent_unanswered: str
    # Field key -> the units of its blanks, largest first (e.g. (60, 1): hours and minutes).
    split: dict[str, tuple[int, ...]] = {}
    # Field keys the page shows only when they hold a value or a blank reason.
    hidden_when_empty: frozenset[str] = frozenset()


# Where a numeric field's value goes in its text.
BLANK_MARK: Final = "( )"


def number_text(number: int | float) -> str:
    """A number as text: without a decimal point when it is a whole number (3.0 -> "3"),
    else Python's `str` (2.5 -> "2.5")."""
    if isinstance(number, float) and number.is_integer():
        return str(int(number))
    return str(number)


class Questionnaire(_Frozen):
    url: str
    version: str
    title: str
    items: tuple[Item, ...]
    sections: tuple[Section, ...] = ()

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


# --- Turn types: what the interpreter (A) takes and gives, and what a turn leaves behind ---


class Action(StrEnum):
    NEXT = "NEXT"
    CORRECT = "CORRECT"
    REASK = "REASK"
    CONFIRM = "CONFIRM"
    HOLD = "HOLD"
    SKIP = "SKIP"
    REDIRECT = "REDIRECT"


# Actions that ask an item again; their item is the first target's (requirements §4, Q75).
REASKING_ACTIONS: Final[frozenset[Action]] = frozenset({Action.REASK, Action.CONFIRM})


class AValue(_Frozen):
    key: str
    value: SavedValue | None
    precision: str
    status: str
    save: bool


class AOutput(_Frozen):
    values: tuple[AValue, ...]
    action: Action
    reason: str | None = None
    targets: tuple[str, ...] | None = None
    note: str | None = None
    next_item: str


class StateEntry(_Frozen):
    status: str
    value: SavedValue | None


class AInput(_Frozen):
    question_id: str
    current_question: str
    user_utterance: str
    state: dict[str, StateEntry]


# What follows the last item (requirements §16 "문항").
END_ITEM: Final = "END"

# The only blank-reason code the service itself makes; every other code comes from A.
REASK_LIMIT: Final = "REASK_LIMIT"


class PendingReask(_Frozen):
    item_id: str
    fields: dict[str, str]  # target field -> the status A gave it
    ask: str
    previous: str | None = None
    current: str | None = None


PatientId = NewType("PatientId", str)


class SessionStatus(StrEnum):
    ACTIVE = "active"
    ENDED = "ended"
    ABORTED = "aborted"
    CLOSED = "closed"


class SessionState(_Frozen):
    questionnaire_url: str
    questionnaire_version: str
    saved: dict[str, SavedValue] = {}
    blank_reasons: dict[str, str] = {}
    closed: frozenset[str] = frozenset()
    current_item: str | None = None
    last_reply: str | None = None
    reask_item: str | None = None
    reask_count: int = 0
    pending: PendingReask | None = None
    failure_streak: int = 0
    status: SessionStatus = SessionStatus.ACTIVE


class FailureKind(StrEnum):
    FORMAT_VIOLATION = "format_violation"
    SERVER_ERROR = "server_error"
    NO_RESPONSE = "no_response"
    TIMEOUT_AFTER_FIRST_TOKEN = "timeout_after_first_token"
    TRUNCATED = "truncated"
    UNBUILDABLE = "unbuildable"


# Failures that count toward the consecutive-failure abort (Q20, Q64).
COUNTED_FAILURES: Final[frozenset[FailureKind]] = frozenset(FailureKind) - {FailureKind.NO_RESPONSE}


# Failures that get a model-error record: every model defect, not "no response" (design 10.8).
RECORDED_FAILURES: Final[frozenset[FailureKind]] = frozenset(FailureKind) - {
    FailureKind.NO_RESPONSE
}


class TurnFailure(_Frozen):
    kind: FailureKind

    @property
    def counted(self) -> bool:
        return self.kind in COUNTED_FAILURES


class ModelErrorRecord(_Frozen):
    kind: FailureKind
    raw_output: str | None
    model_input: dict[str, object]
    # UNBUILDABLE only: the key the questionnaire data lacks, or the PhraseRenderError message.
    detail: str | None = None


class TurnRecord(_Frozen):
    a_input: AInput | None
    a_output_raw: str | None
    b_input: dict[str, object] | None
    reply: str


class TurnResult(_Frozen):
    state: SessionState
    reply: str | None
    failure: TurnFailure | None
    record: TurnRecord | None
    model_errors: tuple[ModelErrorRecord, ...]


# --- Storage types: what the storage ports keep (phase 4 design §6) ---


class QuestionnaireContent(_Frozen):
    """The three questionnaire files' text, as registered."""

    questionnaire_json: str
    phrases_yaml: str
    phrase_tables_yaml: str


class QuestionnaireVersion(_Frozen):
    id: int
    url: str
    version: str
    title: str
    content_hash: str
    content: QuestionnaireContent
    active: bool
    registered_at: datetime


class StoredSession(_Frozen):
    id: UUID
    owner_id: PatientId
    questionnaire_version_id: int
    state: SessionState
    turn_count: int
    # The turn lease: who holds the session and since when (design §15.1).
    processing_token: UUID | None
    processing_since: datetime | None
    created_at: datetime
    updated_at: datetime


class StoredTurn(_Frozen):
    """A successful turn. The first turn has no utterance and no A; the closing path has no B."""

    session_id: UUID
    seq: int
    utterance: str | None
    reply: str
    a_input: dict[str, object] | None
    a_output_raw: str | None
    b_input: dict[str, object] | None
    created_at: datetime


class StoredModelError(_Frozen):
    """A model-error record; `turn_seq` is the attempted turn's number (turn_count + 1)."""

    session_id: UUID
    turn_seq: int
    kind: FailureKind
    raw_output: str | None
    model_input: dict[str, object]
    detail: str | None
    # The session state when the turn started (design §15.15).
    session_state: dict[str, object]
    created_at: datetime
    id: int | None = None


# --- Identity types: what the identity provider answers and what the accounts store keeps
# (phase 5 design §5, §6, §7, §15.4) ---


class Introspection(_Frozen):
    """A token's introspection. `roles` are the subject's realm roles now, not at issue."""

    active: bool
    sub: str | None = None
    client_id: str | None = None
    roles: frozenset[str] = frozenset()


class UserStatus(_Frozen):
    """A user's account state now; `roles` are the effective realm roles."""

    enabled: bool
    roles: frozenset[str]


class Tokens(_Frozen):
    access_token: str
    refresh_token: str
    id_token: str | None
    access_expires_at: datetime


class CreatedClient(_Frozen):
    """A new API-key client. `secret` is shown to the patient once and never stored."""

    client_id: str
    client_uuid: str
    secret: str


class StoredWebSession(_Frozen):
    """A web session. `id_hash` is the hex SHA-256 of the cookie value, never the value."""

    id_hash: str
    sub: str
    tokens: Tokens
    csrf_token: str
    created_at: datetime
    last_seen_at: datetime


class StoredApiKey(_Frozen):
    """A patient's API key: the identity provider's client and who owns it."""

    client_id: str
    client_uuid: str
    owner_sub: str
    label: str
    created_at: datetime
