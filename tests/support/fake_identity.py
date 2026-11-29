"""An in-memory identity provider for tests, mirroring Keycloak's measured semantics
(docs/research/keycloak-and-auth.md §2).

- A user token is active while its user is enabled and its session lives; introspection
  gives the user's roles now, not the roles the token was issued with.
- Disabling or deleting a user ends the user's sessions, so their tokens stay inactive.
- Refresh tokens rotate: a refresh spends the token it was given. Using a spent one is
  refused and ends the session, so the newest tokens die too. Earlier access tokens
  stay active after a refresh, and logout takes a spent token as well.
- A key-client token is active while its client exists. It names the client and carries
  no patient role, and the owner's state does not reach it: the caller checks the owner
  through `user_status`.

Tests drive it with the helpers below the port methods. With `unreachable` set, every
port method but `ping` raises IdentityProviderError and changes nothing, and `ping`
returns False; the helpers still work.
"""

import secrets
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Final
from uuid import uuid4

from openit.domain.ports import Clock, IdentityProviderError
from openit.domain.types import CreatedClient, Introspection, Tokens, UserStatus

KEY_PREFIX: Final = "key-"
ACCESS_LIFETIME: Final = timedelta(minutes=5)


class _SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


@dataclass
class _User:
    enabled: bool
    roles: set[str]


@dataclass(frozen=True)
class _KeyClient:
    created: CreatedClient
    owner_sub: str
    label: str
    # The client's service-account user: the subject of its tokens.
    service_account_sub: str


@dataclass
class _State:
    users: dict[str, _User] = field(default_factory=dict)
    # Live sessions: session id -> sub.
    sessions: dict[str, str] = field(default_factory=dict)
    # Token -> the session it belongs to.
    access_tokens: dict[str, str] = field(default_factory=dict)
    refresh_tokens: dict[str, str] = field(default_factory=dict)
    spent_refresh_tokens: set[str] = field(default_factory=set)
    # Key clients by client_uuid, and key tokens -> client_id.
    clients: dict[str, _KeyClient] = field(default_factory=dict)
    key_tokens: dict[str, str] = field(default_factory=dict)


class FakeIdentityProvider:
    def __init__(self, *, clock: Clock | None = None, web_client_id: str = "openit-web") -> None:
        self.unreachable = False
        self._clock = clock or _SystemClock()
        self._web_client_id = web_client_id
        self._state = _State()

    # --- IdentityProvider ---

    async def introspect(self, token: str) -> Introspection:
        self._reach()
        state = self._state
        if token in state.access_tokens:
            session_id = state.access_tokens[token]
            if not self._session_usable(session_id):
                return Introspection(active=False)
            sub = state.sessions[session_id]
            roles = frozenset(state.users[sub].roles)
            return Introspection(active=True, sub=sub, client_id=self._web_client_id, roles=roles)
        if token in state.key_tokens:
            client = self._client_by_id(state.key_tokens[token])
            if client is None:
                return Introspection(active=False)
            return Introspection(
                active=True,
                sub=client.service_account_sub,
                client_id=client.created.client_id,
            )
        return Introspection(active=False)

    async def user_status(self, sub: str) -> UserStatus | None:
        self._reach()
        user = self._state.users.get(sub)
        if user is None:
            return None
        return UserStatus(enabled=user.enabled, roles=frozenset(user.roles))

    async def create_key_client(self, owner_sub: str, label: str) -> CreatedClient:
        self._reach()
        created = CreatedClient(
            client_id=f"{KEY_PREFIX}{uuid4()}",
            client_uuid=str(uuid4()),
            secret=secrets.token_urlsafe(32),
        )
        self._state.clients[created.client_uuid] = _KeyClient(
            created=created, owner_sub=owner_sub, label=label, service_account_sub=str(uuid4())
        )
        return created

    async def delete_client(self, client_uuid: str) -> None:
        self._reach()
        self._state.clients.pop(client_uuid, None)

    async def list_key_clients(self) -> list[tuple[str, str]]:
        self._reach()
        return [
            (client.created.client_id, client.created.client_uuid)
            for client in self._state.clients.values()
            if client.created.client_id.startswith(KEY_PREFIX)
        ]

    async def refresh(self, refresh_token: str) -> Tokens | None:
        self._reach()
        session_id = self._state.refresh_tokens.get(refresh_token)
        if session_id is None or not self._session_usable(session_id):
            return None
        if refresh_token in self._state.spent_refresh_tokens:
            del self._state.sessions[session_id]
            return None
        self._state.spent_refresh_tokens.add(refresh_token)
        return self._issue(session_id)

    async def end_session(self, refresh_token: str) -> None:
        self._reach()
        session_id = self._state.refresh_tokens.get(refresh_token)
        if session_id is not None:
            self._state.sessions.pop(session_id, None)

    async def ping(self) -> bool:
        return not self.unreachable

    # --- Test helpers ---

    def add_user(self, sub: str, roles: tuple[str, ...] = (), enabled: bool = True) -> None:
        self._state.users[sub] = _User(enabled=enabled, roles=set(roles))

    def grant(self, sub: str, role: str) -> None:
        self._state.users[sub].roles.add(role)

    def revoke(self, sub: str, role: str) -> None:
        self._state.users[sub].roles.discard(role)

    def disable(self, sub: str) -> None:
        """Disable the user and end the user's sessions."""
        self._state.users[sub].enabled = False
        self._end_sessions_of(sub)

    def delete_user(self, sub: str) -> None:
        del self._state.users[sub]
        self._end_sessions_of(sub)

    def login(self, sub: str) -> Tokens:
        """A new session's tokens; ValueError for an unknown or disabled user."""
        user = self._state.users.get(sub)
        if user is None or not user.enabled:
            raise ValueError("the user cannot log in")
        session_id = str(uuid4())
        self._state.sessions[session_id] = sub
        return self._issue(session_id)

    def key_token(self, client_id: str) -> str:
        """A client-credentials token of a key client; ValueError for an unknown client."""
        if self._client_by_id(client_id) is None:
            raise ValueError("no such client")
        token = secrets.token_urlsafe(32)
        self._state.key_tokens[token] = client_id
        return token

    # --- Internals ---

    def _reach(self) -> None:
        if self.unreachable:
            raise IdentityProviderError("the identity provider is unreachable")

    def _issue(self, session_id: str) -> Tokens:
        tokens = Tokens(
            access_token=secrets.token_urlsafe(32),
            refresh_token=secrets.token_urlsafe(32),
            id_token=secrets.token_urlsafe(32),
            access_expires_at=self._clock.now() + ACCESS_LIFETIME,
        )
        self._state.access_tokens[tokens.access_token] = session_id
        self._state.refresh_tokens[tokens.refresh_token] = session_id
        return tokens

    def _session_usable(self, session_id: str) -> bool:
        sub = self._state.sessions.get(session_id)
        user = None if sub is None else self._state.users.get(sub)
        return user is not None and user.enabled

    def _end_sessions_of(self, sub: str) -> None:
        sessions = self._state.sessions
        for session_id in [key for key, owner in sessions.items() if owner == sub]:
            del sessions[session_id]

    def _client_by_id(self, client_id: str) -> _KeyClient | None:
        for client in self._state.clients.values():
            if client.created.client_id == client_id:
                return client
        return None
