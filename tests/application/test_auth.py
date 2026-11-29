"""AuthService checks live approval on every request (phase 5 design §5, §6, §15.10,
§15.18; ADR 0005): API-key bearer tokens through the key's owner, web sessions through
their own tokens. Session IDs reach the store only as their SHA-256."""

import asyncio
import hashlib
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest

from openit.application.auth import AuthService, NewSession
from openit.application.errors import (
    CsrfMismatch,
    IdentityUnavailable,
    NotApproved,
    NotAuthenticated,
)
from openit.domain.ports import Clock, IdentityProviderError, UnitOfWorkFactory
from openit.domain.types import Introspection, PatientId, StoredApiKey, StoredWebSession, Tokens
from tests.support.fake_identity import FakeIdentityProvider
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
ROLE = "patient"
ALICE = "alice-sub"
IDLE = timedelta(minutes=30)
MAX_AGE = timedelta(hours=12)


class SteppingClock:
    def __init__(self) -> None:
        self.current = NOW

    def now(self) -> datetime:
        return self.current

    def advance(self, by: timedelta) -> None:
        self.current += by


def _hash(session_id: str) -> str:
    return hashlib.sha256(session_id.encode()).hexdigest()


class ScriptedIdp(FakeIdentityProvider):
    """The fake with switches for what Keycloak may do but the fake never does."""

    def __init__(self, *, clock: Clock) -> None:
        super().__init__(clock=clock)
        self.drop_sub = False
        self.end_session_error: Exception | None = None
        # Set to make the next refresh lose a race: another request refreshes with the
        # same refresh token first and stores the result through this callback, and
        # rotation then refuses the token for this one.
        self.lose_refresh_race: Callable[[Tokens], Awaitable[None]] | None = None
        self.refresh_calls = 0
        # A refresh of this token waits until the event is set.
        self.held: dict[str, asyncio.Event] = {}

    async def introspect(self, token: str) -> Introspection:
        introspection = await super().introspect(token)
        return introspection.model_copy(update={"sub": None}) if self.drop_sub else introspection

    async def refresh(self, refresh_token: str) -> Tokens | None:
        self.refresh_calls += 1
        # As over a network, other requests run while this one waits for the answer.
        await asyncio.sleep(0.01)
        if refresh_token in self.held:
            await self.held[refresh_token].wait()
        if self.lose_refresh_race is not None:
            store, self.lose_refresh_race = self.lose_refresh_race, None
            winner = await super().refresh(refresh_token)
            assert winner is not None
            await store(winner)
            return None
        return await super().refresh(refresh_token)

    async def end_session(self, refresh_token: str) -> None:
        if self.end_session_error is not None:
            raise self.end_session_error
        await super().end_session(refresh_token)


class Setup:
    def __init__(self) -> None:
        self.clock = SteppingClock()
        self.factory: UnitOfWorkFactory = memory_uow_factory()
        self.idp = ScriptedIdp(clock=self.clock)
        self.service = AuthService(self.factory, self.idp, self.clock, patient_role=ROLE)
        self.idp.add_user(ALICE, roles=(ROLE,))

    async def key_token(self, owner: str = ALICE, *, stored: bool = True) -> str:
        """A bearer token of a new API key owned by `owner`."""
        created = await self.idp.create_key_client(owner, "laptop")
        if stored:
            async with self.factory() as uow:
                key = StoredApiKey(
                    client_id=created.client_id,
                    client_uuid=created.client_uuid,
                    owner_sub=owner,
                    label="laptop",
                    created_at=self.clock.now(),
                )
                assert await uow.api_keys.add_if_under_limit(key, 5)
                await uow.commit()
        return self.idp.key_token(created.client_id)

    async def login(self, sub: str = ALICE, replace: str | None = None) -> NewSession:
        return await self.service.start_session(self.idp.login(sub), sub, replace)

    async def stored(self, session_id: str) -> StoredWebSession | None:
        async with self.factory() as uow:
            return await uow.web_sessions.get(_hash(session_id))

    async def put(
        self,
        session_id: str,
        tokens: Tokens,
        *,
        created_at: datetime,
        last_seen_at: datetime,
        sub: str = ALICE,
    ) -> None:
        async with self.factory() as uow:
            await uow.web_sessions.add(
                StoredWebSession(
                    id_hash=_hash(session_id),
                    sub=sub,
                    tokens=tokens,
                    csrf_token="csrf",
                    created_at=created_at,
                    last_seen_at=last_seen_at,
                )
            )
            await uow.commit()


async def _reason(setup: Setup, session_id: str) -> str:
    with pytest.raises(NotAuthenticated) as caught:
        await setup.service.authenticate_session(session_id)
    return caught.value.reason


async def _bearer_reason(setup: Setup, token: str) -> str:
    with pytest.raises(NotAuthenticated) as caught:
        await setup.service.authenticate_bearer(token)
    return caught.value.reason


async def test_bearer_paths() -> None:
    setup = Setup()
    token = await setup.key_token()

    # Pass: the patient is the key's owner, not the key token's own subject.
    assert await setup.service.authenticate_bearer(token) == PatientId(ALICE)

    # Inactive: a token the provider does not know.
    assert await _bearer_reason(setup, "not-a-token") == "inactive"

    # Unknown key: an active key token whose client is not in our table.
    assert await _bearer_reason(setup, await setup.key_token(stored=False)) == "unknown_key"

    # Owner revoked: the owner's live roles lack the patient role.
    setup.idp.revoke(ALICE, ROLE)
    with pytest.raises(NotApproved):
        await setup.service.authenticate_bearer(token)
    setup.idp.grant(ALICE, ROLE)
    assert await setup.service.authenticate_bearer(token) == PatientId(ALICE)

    # Owner disabled: the key token stays active, the owner check blocks it.
    setup.idp.disable(ALICE)
    assert (await setup.idp.introspect(token)).active
    assert await _bearer_reason(setup, token) == "inactive"

    # Owner missing.
    setup.idp.add_user("bob-sub", roles=(ROLE,))
    bob_token = await setup.key_token("bob-sub")
    assert await setup.service.authenticate_bearer(bob_token) == PatientId("bob-sub")
    setup.idp.delete_user("bob-sub")
    assert await _bearer_reason(setup, bob_token) == "inactive"


async def test_session_paths() -> None:
    setup = Setup()
    session = await setup.login()

    # Pass: the identity carries the session's CSRF token, and last_seen_at moves.
    setup.clock.advance(timedelta(minutes=1))
    identity = await setup.service.authenticate_session(session.session_id)
    assert identity.patient == PatientId(ALICE)
    assert identity.csrf_token == session.csrf_token
    stored = await setup.stored(session.session_id)
    assert stored is not None and stored.last_seen_at == setup.clock.now()

    # Unknown session.
    assert await _reason(setup, "no-such-session") == "unknown_session"

    # Refresh accepted: an expired access token is replaced and the new one checked.
    old_tokens = stored.tokens
    setup.clock.advance(timedelta(minutes=6))
    assert (await setup.service.authenticate_session(session.session_id)).patient == ALICE
    refreshed = await setup.stored(session.session_id)
    assert refreshed is not None
    assert refreshed.tokens != old_tokens
    assert refreshed.tokens.access_expires_at > setup.clock.now()

    # Revoked: the role is gone from the live roles; the row stays for re-approval
    # and logout.
    setup.idp.revoke(ALICE, ROLE)
    with pytest.raises(NotApproved):
        await setup.service.authenticate_session(session.session_id)
    assert await setup.stored(session.session_id) is not None
    setup.idp.grant(ALICE, ROLE)
    assert (await setup.service.authenticate_session(session.session_id)).patient == ALICE

    # Refresh refused: the provider's session has ended; the row goes.
    refused = await setup.login()
    stored_refused = await setup.stored(refused.session_id)
    assert stored_refused is not None
    await setup.idp.end_session(stored_refused.tokens.refresh_token)
    setup.clock.advance(timedelta(minutes=6))
    assert await _reason(setup, refused.session_id) == "inactive"
    assert await setup.stored(refused.session_id) is None

    # Introspection inactive with a live access token: the user is disabled; the row goes.
    setup.clock.advance(timedelta(minutes=1))
    await setup.service.authenticate_session(session.session_id)
    setup.idp.disable(ALICE)
    assert await _reason(setup, session.session_id) == "inactive"
    assert await setup.stored(session.session_id) is None


async def test_session_idle_and_max_age() -> None:
    setup = Setup()
    tokens = setup.idp.login(ALICE)
    now = setup.clock.now()

    # Exactly at the idle and max limits is still alive.
    await setup.put("at-limits", tokens, created_at=now - MAX_AGE, last_seen_at=now - IDLE)
    assert (await setup.service.authenticate_session("at-limits")).patient == ALICE

    # Idle exceeded.
    idle_since = now - IDLE - timedelta(seconds=1)
    await setup.put("idle", tokens, created_at=idle_since, last_seen_at=idle_since)
    assert await _reason(setup, "idle") == "session_expired"
    assert await setup.stored("idle") is None

    # Max age exceeded, though recently active.
    created = now - MAX_AGE - timedelta(seconds=1)
    await setup.put("old", tokens, created_at=created, last_seen_at=now)
    assert await _reason(setup, "old") == "session_expired"
    assert await setup.stored("old") is None


async def test_new_login_replaces_old_session() -> None:
    setup = Setup()
    first = await setup.login()
    second = await setup.login(replace=first.session_id)

    assert second.session_id != first.session_id
    assert second.csrf_token != first.csrf_token
    assert await setup.stored(first.session_id) is None
    assert await _reason(setup, first.session_id) == "unknown_session"
    assert (await setup.service.authenticate_session(second.session_id)).patient == ALICE


async def test_end_session_deletes_even_if_idp_fails() -> None:
    setup = Setup()

    # Reachable: the provider's session ends too, so its refresh token is refused.
    ended = await setup.login()
    stored = await setup.stored(ended.session_id)
    assert stored is not None
    assert await setup.service.end_session(ended.session_id) is True
    assert await setup.stored(ended.session_id) is None
    assert await setup.idp.refresh(stored.tokens.refresh_token) is None

    # Unreachable: the row goes anyway and nothing is raised; the answer says the
    # provider's session may still live (ruling R9).
    session = await setup.login()
    setup.idp.unreachable = True
    assert await setup.service.end_session(session.session_id) is False
    assert await setup.stored(session.session_id) is None

    # An unknown session is a no-op.
    assert await setup.service.end_session("no-such-session") is True


async def test_session_for_logout_skips_approval() -> None:
    setup = Setup()
    session = await setup.login()
    setup.idp.revoke(ALICE, ROLE)

    found = await setup.service.session_for_logout(session.session_id)
    assert found is not None and found.sub == ALICE
    assert await setup.service.session_for_logout("no-such-session") is None


async def test_verify_csrf_constant_time_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    import hmac

    compared: list[tuple[bytes, bytes]] = []
    real = hmac.compare_digest

    def spy(a: bytes, b: bytes) -> bool:
        compared.append((a, b))
        return real(a, b)

    monkeypatch.setattr(hmac, "compare_digest", spy)

    AuthService.verify_csrf("token-a", "token-a")
    with pytest.raises(CsrfMismatch):
        AuthService.verify_csrf("token-a", "token-b")
    with pytest.raises(CsrfMismatch):
        AuthService.verify_csrf("token-a", None)
    assert compared == [(b"token-a", b"token-a"), (b"token-a", b"token-b")]


async def test_verify_csrf_takes_any_str() -> None:
    # A lone surrogate, as a form with an odd charset can carry, is a mismatch, not a crash.
    with pytest.raises(CsrfMismatch):
        AuthService.verify_csrf("token-a", "\ud800")


async def test_idp_error_is_identity_unavailable() -> None:
    setup = Setup()
    token = await setup.key_token()
    session = await setup.login()
    setup.idp.unreachable = True

    with pytest.raises(IdentityUnavailable) as bearer:
        await setup.service.authenticate_bearer(token)
    assert isinstance(bearer.value.__cause__, IdentityProviderError)

    # Introspection fails; the session is kept for when the provider is back.
    with pytest.raises(IdentityUnavailable) as introspect:
        await setup.service.authenticate_session(session.session_id)
    assert isinstance(introspect.value.__cause__, IdentityProviderError)
    assert await setup.stored(session.session_id) is not None

    # Refresh fails the same way.
    setup.clock.advance(timedelta(minutes=6))
    with pytest.raises(IdentityUnavailable) as refresh:
        await setup.service.authenticate_session(session.session_id)
    assert isinstance(refresh.value.__cause__, IdentityProviderError)
    assert await setup.stored(session.session_id) is not None

    setup.idp.unreachable = False
    assert (await setup.service.authenticate_session(session.session_id)).patient == ALICE


async def test_session_id_stored_as_hash_only() -> None:
    setup = Setup()
    session = await setup.login()

    assert len(session.session_id) >= 43  # 32 random bytes, URL-safe base64
    stored = await setup.stored(session.session_id)
    assert stored is not None
    assert stored.id_hash == _hash(session.session_id)
    assert stored.csrf_token == session.csrf_token
    assert stored.sub == ALICE
    assert stored.created_at == stored.last_seen_at == setup.clock.now()
    assert session.session_id not in stored.model_dump_json()
    async with setup.factory() as uow:
        assert await uow.web_sessions.get(session.session_id) is None


async def test_errors_carry_no_identity() -> None:
    setup = Setup()
    token = await setup.key_token()
    session = await setup.login()
    stored = await setup.stored(session.session_id)
    assert stored is not None
    secrets_ = (ALICE, token, session.session_id, stored.tokens.access_token)

    raised: list[Exception] = []
    setup.idp.revoke(ALICE, ROLE)
    for call in (
        setup.service.authenticate_bearer(token),
        setup.service.authenticate_session(session.session_id),
    ):
        with pytest.raises(NotApproved) as caught:
            await call
        raised.append(caught.value)
    setup.idp.unreachable = True
    with pytest.raises(IdentityUnavailable) as unavailable:
        await setup.service.authenticate_bearer(token)
    raised.append(unavailable.value)
    setup.idp.unreachable = False
    setup.idp.disable(ALICE)
    with pytest.raises(NotAuthenticated) as inactive:
        await setup.service.authenticate_bearer(token)
    raised.append(inactive.value)

    for error in raised:
        assert not any(value in str(error) for value in secrets_)


async def test_purge_sessions() -> None:
    setup = Setup()
    tokens = setup.idp.login(ALICE)
    now = setup.clock.now()
    await setup.put("fresh", tokens, created_at=now, last_seen_at=now)
    stale = now - IDLE - timedelta(seconds=1)
    await setup.put("idle", tokens, created_at=stale, last_seen_at=stale)
    await setup.put(
        "old", tokens, created_at=now - MAX_AGE - timedelta(seconds=1), last_seen_at=now
    )

    assert await setup.service.purge_sessions() == 2
    assert await setup.stored("fresh") is not None
    assert await setup.stored("idle") is None
    assert await setup.stored("old") is None


async def test_not_approved_traffic_does_not_extend_idle() -> None:
    setup = Setup()
    session = await setup.login()
    signed_in = setup.clock.now()
    setup.idp.revoke(ALICE, ROLE)

    # Every 6 minutes the access token has expired and is refreshed, yet each request
    # ends in NotApproved, so none of them counts as activity.
    for _ in range(5):
        setup.clock.advance(timedelta(minutes=6))
        with pytest.raises(NotApproved):
            await setup.service.authenticate_session(session.session_id)
        stored = await setup.stored(session.session_id)
        assert stored is not None and stored.last_seen_at == signed_in
        assert stored.tokens.access_expires_at > setup.clock.now()

    setup.clock.advance(timedelta(minutes=6))
    setup.idp.grant(ALICE, ROLE)
    assert await _reason(setup, session.session_id) == "session_expired"
    assert await setup.stored(session.session_id) is None


async def test_session_with_mismatched_sub_is_rejected() -> None:
    setup = Setup()
    setup.idp.add_user("bob-sub", roles=(ROLE,))
    now = setup.clock.now()

    # Bob's live tokens stored under Alice's sub.
    await setup.put("swapped", setup.idp.login("bob-sub"), created_at=now, last_seen_at=now)
    assert await _reason(setup, "swapped") == "inactive"
    assert await setup.stored("swapped") is None

    # An active introspection that names no subject.
    session = await setup.login()
    setup.idp.drop_sub = True
    assert await _reason(setup, session.session_id) == "inactive"
    assert await setup.stored(session.session_id) is None


async def test_concurrent_refresh_rotation_does_not_log_out() -> None:
    """The fallback for a refresh made outside the session's lock."""
    setup = Setup()
    session = await setup.login()
    signed_in = setup.clock.now()
    winners: list[Tokens] = []

    async def other_request_stores(tokens: Tokens) -> None:
        winners.append(tokens)
        async with setup.factory() as uow:
            await uow.web_sessions.update_tokens(_hash(session.session_id), tokens, signed_in)
            await uow.commit()

    setup.idp.lose_refresh_race = other_request_stores
    setup.clock.advance(timedelta(minutes=6))
    identity = await setup.service.authenticate_session(session.session_id)

    assert identity.patient == PatientId(ALICE)
    assert len(winners) == 1
    stored = await setup.stored(session.session_id)
    assert stored is not None
    assert stored.tokens == winners[0]
    assert stored.last_seen_at == setup.clock.now()


async def test_end_session_deletes_row_on_unexpected_error() -> None:
    setup = Setup()
    session = await setup.login()
    setup.idp.end_session_error = RuntimeError("unexpected")

    with pytest.raises(RuntimeError, match="unexpected"):
        await setup.service.end_session(session.session_id)
    assert await setup.stored(session.session_id) is None


async def test_concurrent_requests_on_an_expired_session_refresh_once() -> None:
    """Refresh tokens rotate (ASVS 10.4.5): a second use of one would end the login."""
    setup = Setup()
    session = await setup.login()
    setup.clock.advance(timedelta(minutes=6))

    identities = await asyncio.gather(
        *(setup.service.authenticate_session(session.session_id) for _ in range(3))
    )

    assert [identity.patient for identity in identities] == [PatientId(ALICE)] * 3
    assert setup.idp.refresh_calls == 1
    # The login lives on: the rotated token refreshes the next time.
    setup.clock.advance(timedelta(minutes=6))
    await setup.service.authenticate_session(session.session_id)
    assert setup.idp.refresh_calls == 2
    assert setup.service._refresh_locks == {}


async def test_a_refused_refresh_is_not_tried_again_by_the_waiting_requests() -> None:
    setup = Setup()
    session = await setup.login()
    stored = await setup.stored(session.session_id)
    assert stored is not None
    await setup.idp.end_session(stored.tokens.refresh_token)
    setup.clock.advance(timedelta(minutes=6))

    results = await asyncio.gather(
        *(setup.service.authenticate_session(session.session_id) for _ in range(3)),
        return_exceptions=True,
    )

    assert all(isinstance(result, NotAuthenticated) for result in results), results
    assert setup.idp.refresh_calls == 1
    assert await setup.stored(session.session_id) is None
    assert setup.service._refresh_locks == {}


async def test_requests_waiting_on_a_failed_refresh_fail_with_it() -> None:
    """One unanswered refresh, not one per waiting request: the timeouts would add up, and
    a token the provider had already rotated would be spent again."""
    setup = Setup()
    session = await setup.login()
    setup.clock.advance(timedelta(minutes=6))
    setup.idp.unreachable = True

    results = await asyncio.gather(
        *(setup.service.authenticate_session(session.session_id) for _ in range(3)),
        return_exceptions=True,
    )

    assert all(isinstance(result, IdentityUnavailable) for result in results), results
    assert all(
        isinstance(result.__cause__, IdentityProviderError)
        for result in results
        if isinstance(result, IdentityUnavailable)
    )
    assert setup.idp.refresh_calls == 1
    assert await setup.stored(session.session_id) is not None
    assert setup.service._refresh_locks == {}

    # The next request, after the burst, tries again.
    setup.idp.unreachable = False
    assert (await setup.service.authenticate_session(session.session_id)).patient == ALICE
    assert setup.idp.refresh_calls == 2


async def test_refreshing_one_session_does_not_hold_up_another() -> None:
    setup = Setup()
    slow, quick = await setup.login(), await setup.login()
    stored = await setup.stored(slow.session_id)
    assert stored is not None
    release = asyncio.Event()
    setup.idp.held[stored.tokens.refresh_token] = release
    setup.clock.advance(timedelta(minutes=6))

    waiting = asyncio.create_task(setup.service.authenticate_session(slow.session_id))
    async with asyncio.timeout(2):
        assert (await setup.service.authenticate_session(quick.session_id)).patient == ALICE
    assert not waiting.done()
    release.set()
    assert (await waiting).patient == ALICE
    assert setup.service._refresh_locks == {}


async def test_the_refresh_lock_goes_when_a_refresh_fails_or_is_cancelled() -> None:
    setup = Setup()
    session = await setup.login()
    stored = await setup.stored(session.session_id)
    assert stored is not None
    setup.clock.advance(timedelta(minutes=6))

    setup.idp.unreachable = True
    with pytest.raises(IdentityUnavailable):
        await setup.service.authenticate_session(session.session_id)
    assert setup.service._refresh_locks == {}
    setup.idp.unreachable = False

    # One request refreshes, another waits for it and is cancelled while waiting.
    release = asyncio.Event()
    setup.idp.held[stored.tokens.refresh_token] = release
    first = asyncio.create_task(setup.service.authenticate_session(session.session_id))
    second = asyncio.create_task(setup.service.authenticate_session(session.session_id))
    await asyncio.sleep(0.05)
    second.cancel()
    with pytest.raises(asyncio.CancelledError):
        await second
    release.set()
    assert (await first).patient == ALICE
    assert setup.service._refresh_locks == {}


async def test_session_limits_are_the_idle_limit_and_what_is_left_of_the_maximum_age() -> None:
    setup = Setup()
    session = await setup.login()
    setup.clock.advance(timedelta(minutes=20))
    identity = await setup.service.authenticate_session(session.session_id)

    limits = setup.service.session_limits(identity)
    setup.clock.advance(MAX_AGE)
    spent = setup.service.session_limits(identity)

    assert limits.idle_seconds == IDLE.total_seconds()
    assert limits.remaining_seconds == (MAX_AGE - timedelta(minutes=20)).total_seconds()
    assert spent.remaining_seconds == 0
