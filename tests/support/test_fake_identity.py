"""The fake identity provider follows Keycloak's measured revocation semantics
(docs/research/keycloak-and-auth.md §2)."""

from datetime import UTC, datetime, timedelta

import pytest

from openit.domain.ports import IdentityProvider, IdentityProviderError
from openit.domain.types import Introspection, UserStatus
from tests.support.fake_identity import FakeIdentityProvider

T0 = datetime(2026, 11, 29, 9, 0, tzinfo=UTC)
PATIENT = "patient"


class FixedClock:
    def __init__(self, now: datetime) -> None:
        self.current = now

    def now(self) -> datetime:
        return self.current


def _idp() -> FakeIdentityProvider:
    return FakeIdentityProvider(clock=FixedClock(T0))


def test_fake_identity_is_an_identity_provider() -> None:
    idp: IdentityProvider = _idp()
    assert idp is not None


@pytest.mark.asyncio
async def test_fake_identity_rotates_refresh_tokens() -> None:
    idp = _idp()
    idp.add_user("alice", roles=(PATIENT,))
    first = idp.login("alice")
    second = await idp.refresh(first.refresh_token)
    assert second is not None
    assert second.refresh_token != first.refresh_token
    # The earlier access token lives on until it expires.
    assert (await idp.introspect(first.access_token)).active

    # A spent token is refused and ends the session.
    assert await idp.refresh(first.refresh_token) is None
    assert not (await idp.introspect(second.access_token)).active
    assert await idp.refresh(second.refresh_token) is None

    # Logout takes a spent token too.
    third = idp.login("alice")
    fourth = await idp.refresh(third.refresh_token)
    assert fourth is not None
    await idp.end_session(third.refresh_token)
    assert not (await idp.introspect(fourth.access_token)).active


@pytest.mark.asyncio
async def test_fake_identity_revocation_and_disable() -> None:
    idp = _idp()
    idp.add_user("alice", roles=(PATIENT,))
    tokens = idp.login("alice")
    assert tokens.access_expires_at == T0 + timedelta(minutes=5)
    assert tokens.id_token is not None

    seen = await idp.introspect(tokens.access_token)
    assert seen.active
    assert seen.sub == "alice"
    assert seen.client_id == "openit-web"
    assert seen.roles == frozenset({PATIENT})

    # Roles are the current ones, not the ones the token was issued with.
    idp.revoke("alice", PATIENT)
    assert await idp.introspect(tokens.access_token) == Introspection(
        active=True, sub="alice", client_id="openit-web", roles=frozenset()
    )
    assert await idp.user_status("alice") == UserStatus(enabled=True, roles=frozenset())
    idp.grant("alice", PATIENT)
    assert (await idp.introspect(tokens.access_token)).roles == frozenset({PATIENT})

    refreshed = await idp.refresh(tokens.refresh_token)
    assert refreshed is not None
    assert refreshed.access_token != tokens.access_token
    assert (await idp.introspect(refreshed.access_token)).active

    # Ending the session ends every token of it.
    await idp.end_session(refreshed.refresh_token)
    for token in (tokens.access_token, refreshed.access_token):
        assert not (await idp.introspect(token)).active
    assert await idp.refresh(tokens.refresh_token) is None
    await idp.end_session(refreshed.refresh_token)

    # Disabling ends the user's sessions at once.
    second = idp.login("alice")
    assert (await idp.introspect(second.access_token)).active
    idp.disable("alice")
    assert await idp.introspect(second.access_token) == Introspection(active=False)
    assert await idp.refresh(second.refresh_token) is None
    assert await idp.user_status("alice") == UserStatus(enabled=False, roles=frozenset({PATIENT}))
    with pytest.raises(ValueError):
        idp.login("alice")

    # So does deleting the user.
    idp.add_user("bob", roles=(PATIENT,))
    third = idp.login("bob")
    idp.delete_user("bob")
    assert not (await idp.introspect(third.access_token)).active
    assert await idp.refresh(third.refresh_token) is None
    assert await idp.user_status("bob") is None
    assert await idp.user_status("nobody") is None
    assert not (await idp.introspect("not-a-token")).active


@pytest.mark.asyncio
async def test_fake_identity_key_clients() -> None:
    idp = _idp()
    idp.add_user("alice", roles=(PATIENT,))
    first = await idp.create_key_client("alice", "laptop")
    second = await idp.create_key_client("alice", "phone")
    assert first.client_id.startswith("key-")
    assert len({first.client_id, second.client_id}) == 2
    assert len({first.client_uuid, second.client_uuid}) == 2
    assert first.secret != second.secret
    assert sorted(await idp.list_key_clients()) == sorted(
        [(first.client_id, first.client_uuid), (second.client_id, second.client_uuid)]
    )

    # A key token names its client and carries no patient role; the owner is checked
    # through user_status.
    token = idp.key_token(first.client_id)
    seen = await idp.introspect(token)
    assert seen.active
    assert seen.client_id == first.client_id
    assert seen.sub != "alice"
    assert PATIENT not in seen.roles
    # The owner's state does not reach the key token.
    idp.disable("alice")
    assert (await idp.introspect(token)).active

    await idp.delete_client(first.client_uuid)
    assert not (await idp.introspect(token)).active
    assert await idp.list_key_clients() == [(second.client_id, second.client_uuid)]
    await idp.delete_client(first.client_uuid)
    await idp.delete_client("unknown-uuid")
    with pytest.raises(ValueError):
        idp.key_token(first.client_id)
    assert await idp.ping()


@pytest.mark.asyncio
async def test_fake_identity_unreachable_raises() -> None:
    idp = _idp()
    idp.add_user("alice", roles=(PATIENT,))
    tokens = idp.login("alice")
    client = await idp.create_key_client("alice", "laptop")

    idp.unreachable = True
    calls = [
        idp.introspect(tokens.access_token),
        idp.user_status("alice"),
        idp.create_key_client("alice", "phone"),
        idp.delete_client(client.client_uuid),
        idp.list_key_clients(),
        idp.refresh(tokens.refresh_token),
        idp.end_session(tokens.refresh_token),
    ]
    for call in calls:
        with pytest.raises(IdentityProviderError):
            await call
    # ping reports the outage instead of raising.
    assert await idp.ping() is False

    # Nothing changed while it was unreachable.
    idp.unreachable = False
    assert (await idp.introspect(tokens.access_token)).active
    assert await idp.list_key_clients() == [(client.client_id, client.client_uuid)]
    assert await idp.ping()
