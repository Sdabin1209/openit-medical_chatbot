"""The authorization matrix in the default suite (phase 5 design §13, §15.1): the real
credential checks and routes, over the fake identity provider and the in-memory store."""

import pytest

from openit.domain.types import PatientId
from openit.interfaces.api.app import create_app
from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
from tests.interfaces.api.conftest import ROLE, ApiSetup, client_for
from tests.interfaces.api.test_create_app import offline_settings
from tests.support.authorization_matrix import EXPECTED, Actor, protected_routes, run_matrix


def test_every_protected_route_has_a_row() -> None:
    # From the service app itself; its routes need no lifespan to be listed.
    assert protected_routes(create_app(offline_settings())) == set(EXPECTED)


@pytest.mark.asyncio
async def test_authorization_matrix(api: ApiSetup) -> None:
    app = api.authenticating_app()
    assert protected_routes(app) == set(EXPECTED), "a route has no expected row"

    async def web_login(sub: str, roles: tuple[str, ...]) -> dict[str, str]:
        """The headers of the user's browser: the session cookie and its CSRF token."""
        api.idp.add_user(sub, roles=roles)
        session = await api.auth.start_session(api.idp.login(sub), sub, None)
        return {
            "Cookie": f"{SESSION_COOKIE}={session.session_id}",
            CSRF_HEADER: session.csrf_token,
        }

    async with client_for(app) as client:

        async def approved(sub: str) -> Actor:
            """A patient with a web session, an API key and a questionnaire of their own."""
            web = await web_login(sub, (ROLE,))
            key = await api.api_keys.issue(PatientId(sub), "matrix")
            bearer = {"Authorization": f"Bearer {api.idp.key_token(key.client_id)}"}
            started = await client.post("/api/v1/sessions", headers=bearer)
            assert started.status_code == 201, started.text
            return Actor(client, client, bearer, web, started.json()["id"], key.client_id)

        owner = await approved("owner-sub")
        another = await approved("another-sub")
        revoked = await approved("revoked-sub")
        api.idp.revoke("revoked-sub", ROLE)
        never_web = await web_login("never-sub", ())
        never_token = api.idp.login("never-sub").access_token
        actors = {
            "none": Actor(client, client, {}, {}, owner.session_id, owner.client_id),
            "another": Actor(
                client, client, another.bearer, another.web, owner.session_id, owner.client_id
            ),
            "revoked": revoked,
            "never": Actor(
                client,
                client,
                {"Authorization": f"Bearer {never_token}"},
                never_web,
                owner.session_id,
                owner.client_id,
            ),
        }

        assert await run_matrix(actors, owner) == EXPECTED
