"""Ports the domain calls out through. Implementations live in openit.adapters."""

import builtins
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol
from uuid import UUID

from openit.domain.types import (
    AInput,
    AOutput,
    CreatedClient,
    FailureKind,
    Introspection,
    ModelErrorRecord,
    PageWords,
    PatientId,
    Questionnaire,
    QuestionnaireContent,
    QuestionnaireVersion,
    SavedValue,
    SessionState,
    SessionStatus,
    StoredApiKey,
    StoredModelError,
    StoredSession,
    StoredTurn,
    StoredWebSession,
    Tokens,
    UserStatus,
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

    def revisit_utterance(self, item_id: str) -> str:
        """What the patient is taken to say when revisiting the item: the data's
        template with the item's label in its one `{label}` slot."""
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


# --- Questionnaire reading, time and the turn queue ---


class QuestionnaireUnreadable(Exception):
    """The questionnaire content breaks the data contract; the message names the problems."""


@dataclass(frozen=True)
class ReadQuestionnaire:
    questionnaire: Questionnaire
    phrase_book: PhraseBook
    content_hash: str
    page: PageWords | None = None


class QuestionnaireReader(Protocol):
    def read(self, content: QuestionnaireContent) -> ReadQuestionnaire:
        """The questionnaire, its phrase book and its content hash; raises
        QuestionnaireUnreadable when the content breaks the contract."""
        ...


@dataclass(frozen=True)
class SuggestionInput:
    """The item being asked in one session: its questionnaire, the item and the session's
    state. A file implementation looks only at the first three; the state is there for an
    implementation that writes the answers for this patient."""

    questionnaire_url: str
    questionnaire_version: str
    item_id: str
    state: SessionState


class Suggester(Protocol):
    """Ready-made answers the patient may give to the item being asked (Q102). A screen
    help only: nothing here reaches the models."""

    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        """The answers in the order shown; empty when there are none for the request."""
        ...


class Clock(Protocol):
    def now(self) -> datetime:
        """The current time, timezone-aware in UTC."""
        ...


class TurnSlots(Protocol):
    """The slots for turns that may run at once (design §15.12)."""

    def try_acquire(self) -> bool:
        """Take a slot only when one is free now; never waits."""
        ...

    async def acquire(self) -> None:
        """Wait for a slot and take it."""
        ...

    def release(self) -> None: ...


# --- Storage (phase 4 design §6.2, §15.1, §15.2) ---


class DuplicateTurn(Exception):
    """A turn with the same (session_id, seq) is already stored."""


class SessionRepository(Protocol):
    """Sessions and their turn lease.

    A lease is held while `processing_token` is set; it is stale once
    `processing_since < stale_before`. Calls that need the token do nothing and
    return False when the token does not match.
    """

    async def add(self, session: StoredSession) -> None: ...

    async def get(self, session_id: UUID) -> StoredSession | None: ...

    async def list_for(self, owner: PatientId) -> list[StoredSession]:
        """The owner's sessions, newest `updated_at` first."""
        ...

    async def list_active(self) -> list[StoredSession]:
        """Every session whose state is ACTIVE."""
        ...

    async def try_lock(
        self,
        session_id: UUID,
        owner: PatientId,
        token: UUID,
        now: datetime,
        stale_before: datetime,
        *,
        statuses: frozenset[SessionStatus] = frozenset({SessionStatus.ACTIVE}),
    ) -> bool:
        """Take the lease when the owner matches, the state is one of `statuses` (a turn:
        ACTIVE; a revisit: ACTIVE or ENDED), and there is no lease or it is stale. Sets
        `processing_token=token`, `processing_since=now`."""
        ...

    async def refresh_lock(self, session_id: UUID, token: UUID, now: datetime) -> bool:
        """Set `processing_since=now` when the token matches."""
        ...

    async def save_state(
        self, session_id: UUID, token: UUID, state: SessionState, turn_count: int, now: datetime
    ) -> bool:
        """When the token matches: store the state and turn count, set `updated_at=now`,
        and release the lease."""
        ...

    async def unlock(self, session_id: UUID, token: UUID) -> bool:
        """Release the lease when the token matches."""
        ...

    async def replace_state(
        self, session_id: UUID, state: SessionState, questionnaire_version_id: int, now: datetime
    ) -> None:
        """Move the session onto another questionnaire version; the lease is not checked
        or changed."""
        ...

    async def clear_all_locks(self) -> int:
        """Release every lease; the number released."""
        ...

    async def delete(self, session_id: UUID, stale_before: datetime) -> bool:
        """Delete the session with its turns and model errors, unless it holds a lease
        that is not stale. False when nothing was deleted."""
        ...


class TurnRepository(Protocol):
    async def add(self, turn: StoredTurn) -> None:
        """Raises DuplicateTurn when (session_id, seq) is already stored."""
        ...

    async def list_for(self, session_id: UUID) -> list[StoredTurn]:
        """The session's turns in seq order."""
        ...


class ModelErrorRepository(Protocol):
    async def add(self, record: StoredModelError) -> None:
        """Store the record under a new id; the record's own id is ignored."""
        ...

    async def list(
        self, session_id: UUID | None = None, since: datetime | None = None
    ) -> builtins.list[StoredModelError]:
        """Records in `created_at` order, of one session and from `since` on when given."""
        ...

    async def get(self, record_id: int) -> StoredModelError | None: ...

    async def delete(self, record_id: int) -> bool: ...

    async def delete_for_session(self, session_id: UUID) -> int: ...

    async def purge_before(self, cutoff: datetime) -> int:
        """Delete the records created before `cutoff`; the number deleted."""
        ...


class QuestionnaireRepository(Protocol):
    async def add(self, version: QuestionnaireVersion) -> int:
        """Store the version under a new id and return it; the version's own id is ignored."""
        ...

    async def get(self, version_id: int) -> QuestionnaireVersion | None: ...

    async def get_by(self, url: str, version: str) -> QuestionnaireVersion | None: ...

    async def active(self) -> QuestionnaireVersion | None: ...

    async def set_active(self, version_id: int) -> None:
        """Make this version the only active one."""
        ...


class WebSessionRepository(Protocol):
    """Web sessions under the hash of their cookie value; hashing is the caller's job.
    Writes to an unknown `id_hash` do nothing."""

    async def add(self, session: StoredWebSession) -> None: ...

    async def get(self, id_hash: str) -> StoredWebSession | None: ...

    async def update_tokens(self, id_hash: str, tokens: Tokens, now: datetime) -> None:
        """Store the new token set and set `last_seen_at=now`."""
        ...

    async def touch(self, id_hash: str, now: datetime) -> None:
        """Set `last_seen_at=now`."""
        ...

    async def delete(self, id_hash: str) -> bool: ...

    async def purge(self, idle_before: datetime, created_before: datetime) -> int:
        """Delete the sessions with `last_seen_at < idle_before` or
        `created_at < created_before`; the number deleted."""
        ...


class ApiKeyRepository(Protocol):
    async def add_if_under_limit(self, key: StoredApiKey, limit: int) -> bool:
        """Store the key when its owner has fewer than `limit` keys, counting this unit
        of work's own uncommitted writes; False, storing nothing, otherwise."""
        ...

    async def get(self, client_id: str) -> StoredApiKey | None: ...

    async def list_for(self, owner_sub: str) -> list[StoredApiKey]:
        """The owner's keys in `created_at` order, ties broken by `client_id`."""
        ...

    async def delete(self, client_id: str) -> bool: ...

    async def all(self) -> list[StoredApiKey]: ...


class UnitOfWork(Protocol):
    """One transaction over the repositories. Writes become visible to other units of
    work only after `commit()`; leaving `async with` without committing discards them."""

    sessions: SessionRepository
    turns: TurnRepository
    model_errors: ModelErrorRepository
    questionnaires: QuestionnaireRepository
    web_sessions: WebSessionRepository
    api_keys: ApiKeyRepository

    async def commit(self) -> None: ...

    async def __aenter__(self) -> "UnitOfWork": ...

    async def __aexit__(self, *exc: object) -> None: ...


UnitOfWorkFactory = Callable[[], UnitOfWork]


# --- Identity (phase 5 design §6, §7, §15.4, §15.10) ---


class IdentityProviderError(Exception):
    """The identity provider could not be reached or answered with a server error."""


class IdentityProvider(Protocol):
    """Accounts, tokens and API-key clients at the identity provider. Every method but
    `ping` raises IdentityProviderError when the provider is unreachable or fails."""

    async def introspect(self, token: str) -> Introspection:
        """The token's state now. Inactive once the user is disabled or deleted, the
        session has ended, or the token's client is deleted."""
        ...

    async def user_status(self, sub: str) -> UserStatus | None:
        """The user's account state now; None when there is no such user."""
        ...

    async def create_key_client(self, owner_sub: str, label: str) -> CreatedClient:
        """A new API-key client whose `client_id` starts with `key-`."""
        ...

    async def delete_client(self, client_uuid: str) -> None:
        """Delete the client; an unknown client counts as deleted."""
        ...

    async def list_key_clients(self) -> list[tuple[str, str]]:
        """Every client whose `client_id` starts with `key-`, as (client_id, client_uuid)."""
        ...

    async def refresh(self, refresh_token: str) -> Tokens | None:
        """A new token set; None when the provider refuses the refresh token."""
        ...

    async def end_session(self, refresh_token: str) -> None:
        """End the provider's session that the refresh token belongs to."""
        ...

    async def ping(self) -> bool:
        """Whether the provider answers; False, never an error, when it does not."""
        ...
