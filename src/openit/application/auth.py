"""Authentication on every request (phase 5 design §5, §6, §15.10, §15.18; ADR 0005).

- An API-key bearer token names a key client, not a patient. The patient is the key's
  owner in our table, whose account and live roles are checked at the identity
  provider on every call; the key token's own subject is never trusted.
- A web session is a server-side row under the SHA-256 of its cookie value. Each call
  checks its idle and maximum age, refreshes an expired access token, and introspects
  it: introspection gives the roles now, so a revoked role blocks at once. Only a
  request that passes counts as activity for the idle limit.
- Refresh tokens rotate (ASVS 10.4.5), and using a spent one ends the login. So one
  session refreshes once at a time, under a lock in this process: there is one app
  process (ADR 0004). When a refresh gets no usable answer, the requests that waited
  for it fail with it instead of each asking again.

Nothing is cached, and an unreachable identity provider fails closed. Each step opens
its own short unit of work, so no transaction stays open across a provider call.
"""

import asyncio
import hashlib
import hmac
import secrets
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from pydantic import BaseModel, ConfigDict

from openit.application.errors import (
    CsrfMismatch,
    IdentityUnavailable,
    NotApproved,
    NotAuthenticated,
    ReauthenticationRequired,
)
from openit.domain.ports import Clock, IdentityProvider, IdentityProviderError, UnitOfWorkFactory
from openit.domain.types import PatientId, StoredWebSession, Tokens


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class WebIdentity(_Frozen):
    patient: PatientId
    csrf_token: str
    # When the patient logged in: the web session's `created_at`, which a token refresh
    # keeps.
    authenticated_at: datetime


class SessionLimits(_Frozen):
    """How long a web session still has, so that its page can clear itself in time."""

    # Seconds without a request that counts as activity.
    idle_seconds: int
    # Seconds left of the session's maximum age.
    remaining_seconds: int


class NewSession(_Frozen):
    """`session_id` is the cookie value; only its hash is stored."""

    session_id: str
    csrf_token: str


@dataclass
class _RefreshLock:
    """One session's refresh lock, how many requests hold or await it, and the failed
    refresh they share. All of it goes when the last of them leaves."""

    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    users: int = 0
    failure: IdentityProviderError | None = None


def _id_hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


@contextmanager
def _reaching_idp() -> Iterator[None]:
    try:
        yield
    except IdentityProviderError as error:
        raise IdentityUnavailable() from error


class AuthService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        idp: IdentityProvider,
        clock: Clock,
        *,
        patient_role: str = "patient",
        idle: timedelta = timedelta(minutes=30),
        max_age: timedelta = timedelta(hours=12),
    ) -> None:
        self._uow_factory = uow_factory
        self._idp = idp
        self._clock = clock
        self._patient_role = patient_role
        self._idle = idle
        self._max_age = max_age
        # By session ID hash; an entry lives only while some request needs it.
        self._refresh_locks: dict[str, _RefreshLock] = {}

    async def authenticate_bearer(self, token: str) -> PatientId:
        """The owner of the API key the token belongs to (design §6.1, §15.10)."""
        with _reaching_idp():
            introspection = await self._idp.introspect(token)
        if not introspection.active:
            raise NotAuthenticated("inactive")
        key = None
        if introspection.client_id is not None:
            async with self._uow_factory() as uow:
                key = await uow.api_keys.get(introspection.client_id)
        if key is None:
            raise NotAuthenticated("unknown_key")
        with _reaching_idp():
            owner = await self._idp.user_status(key.owner_sub)
        if owner is None or not owner.enabled:
            raise NotAuthenticated("inactive")
        if self._patient_role not in owner.roles:
            raise NotApproved()
        return PatientId(key.owner_sub)

    async def authenticate_session(self, session_id: str) -> WebIdentity:
        """The patient of a live, approved web session (design §6.2)."""
        id_hash = _id_hash(session_id)
        session = await self._load(id_hash)
        if session is None:
            raise NotAuthenticated("unknown_session")
        now = self._clock.now()
        if now - session.last_seen_at > self._idle or now - session.created_at > self._max_age:
            await self._delete(id_hash)
            raise NotAuthenticated("session_expired")
        tokens = session.tokens
        if tokens.access_expires_at <= now:
            tokens = await self._refreshed(id_hash)
        with _reaching_idp():
            introspection = await self._idp.introspect(tokens.access_token)
        # A subject other than the one that logged in, or none, is not this session.
        if not introspection.active or introspection.sub != session.sub:
            await self._delete(id_hash)
            raise NotAuthenticated("inactive")
        if self._patient_role not in introspection.roles:
            # The row stays: the patient may be approved again, and logout must work.
            raise NotApproved()
        async with self._uow_factory() as uow:
            await uow.web_sessions.touch(id_hash, now)
            await uow.commit()
        return WebIdentity(
            patient=PatientId(session.sub),
            csrf_token=session.csrf_token,
            authenticated_at=session.created_at,
        )

    async def session_for_logout(self, session_id: str) -> StoredWebSession | None:
        """The stored session, without any approval or expiry check (design §15.1)."""
        return await self._load(_id_hash(session_id))

    async def start_session(
        self, tokens: Tokens, sub: str, replace_session_id: str | None
    ) -> NewSession:
        """A new session for a completed login; the session it replaces, if any, goes
        first (ASVS 7.2.4)."""
        session_id = secrets.token_urlsafe(32)
        csrf_token = secrets.token_urlsafe(32)
        now = self._clock.now()
        async with self._uow_factory() as uow:
            if replace_session_id is not None:
                await uow.web_sessions.delete(_id_hash(replace_session_id))
            await uow.web_sessions.add(
                StoredWebSession(
                    id_hash=_id_hash(session_id),
                    sub=sub,
                    tokens=tokens,
                    csrf_token=csrf_token,
                    created_at=now,
                    last_seen_at=now,
                )
            )
            await uow.commit()
        return NewSession(session_id=session_id, csrf_token=csrf_token)

    async def end_session(self, session_id: str) -> bool:
        """End the provider's session as best effort, then delete the row regardless.

        False when the provider did not end its session, so the caller can log it: a
        misconfiguration must not look like a successful logout (ruling R9)."""
        id_hash = _id_hash(session_id)
        session = await self._load(id_hash)
        if session is None:
            return True
        try:
            await self._idp.end_session(session.tokens.refresh_token)
        except IdentityProviderError:
            return False
        finally:
            await self._delete(id_hash)
        return True

    def session_limits(self, identity: WebIdentity) -> SessionLimits:
        """The idle limit, and what is left of the identity's maximum age."""
        left = identity.authenticated_at + self._max_age - self._clock.now()
        return SessionLimits(
            idle_seconds=int(self._idle.total_seconds()),
            remaining_seconds=max(0, int(left.total_seconds())),
        )

    def require_recent_login(self, identity: WebIdentity, max_age: timedelta) -> None:
        """Raise ReauthenticationRequired when the login is older than `max_age` (ASVS 7.5.1)."""
        if self._clock.now() - identity.authenticated_at > max_age:
            raise ReauthenticationRequired()

    @staticmethod
    def verify_csrf(expected: str, given: str | None) -> None:
        """Compare in constant time; CsrfMismatch when `given` is missing or differs."""
        # "surrogatepass" encodes any str, so odd input is a mismatch and never an error.
        if given is None or not hmac.compare_digest(
            expected.encode(errors="surrogatepass"), given.encode(errors="surrogatepass")
        ):
            raise CsrfMismatch()

    async def idp_ping(self) -> bool:
        """Whether the identity provider answers, for readiness; never raises (ruling R1)."""
        return await self._idp.ping()

    async def purge_sessions(self) -> int:
        """Delete the sessions past their idle or maximum age; the number deleted."""
        now = self._clock.now()
        async with self._uow_factory() as uow:
            purged = await uow.web_sessions.purge(now - self._idle, now - self._max_age)
            await uow.commit()
        return purged

    async def _refreshed(self, id_hash: str) -> Tokens:
        """New tokens for a session whose access token has expired. A refresh is not
        activity, so `last_seen_at` stays; only an approved request touches it."""
        async with self._refresh_turn(id_hash) as turn:
            if turn.failure is not None:
                # Asking again would add up the timeouts, and might spend a second time
                # a token that the provider rotated before its answer was lost.
                raise IdentityUnavailable() from turn.failure
            # Read again: a request that held the lock before may have refreshed the
            # session, or ended it.
            session = await self._load(id_hash)
            if session is None:
                raise NotAuthenticated("unknown_session")
            if session.tokens.access_expires_at > self._clock.now():
                return session.tokens
            used = session.tokens.refresh_token
            with _reaching_idp():
                try:
                    refreshed = await self._idp.refresh(used)
                except IdentityProviderError as error:
                    turn.failure = error
                    raise
            if refreshed is None:
                current = await self._load(id_hash)
                if current is not None and current.tokens.refresh_token != used:
                    # The row was refreshed from outside the lock; use what it holds.
                    return current.tokens
                await self._delete(id_hash)
                raise NotAuthenticated("inactive")
            async with self._uow_factory() as uow:
                await uow.web_sessions.update_tokens(id_hash, refreshed, session.last_seen_at)
                await uow.commit()
            return refreshed

    @asynccontextmanager
    async def _refresh_turn(self, id_hash: str) -> AsyncIterator[_RefreshLock]:
        """Hold the session's refresh lock."""
        entry = self._refresh_locks.get(id_hash)
        if entry is None:
            entry = self._refresh_locks[id_hash] = _RefreshLock()
        entry.users += 1
        try:
            async with entry.lock:
                yield entry
        finally:
            entry.users -= 1
            if entry.users == 0:
                del self._refresh_locks[id_hash]

    async def _load(self, id_hash: str) -> StoredWebSession | None:
        async with self._uow_factory() as uow:
            return await uow.web_sessions.get(id_hash)

    async def _delete(self, id_hash: str) -> None:
        async with self._uow_factory() as uow:
            await uow.web_sessions.delete(id_hash)
            await uow.commit()
