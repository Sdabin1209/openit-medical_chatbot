"""`GET /account/sessions/{id}/suggestions`: the web screen's chips (Q102), not in /api/v1."""

import pytest

from openit.domain.ports import SuggestionInput
from openit.domain.types import PatientId
from openit.interfaces.api.auth import SESSION_COOKIE
from tests.application.test_turns import FIRST_ITEM
from tests.interfaces.api.conftest import OWNER, ROLE, ApiSetup, client_for

pytestmark = pytest.mark.asyncio

TEXTS = ("first answer", "second answer")


class Fixed:
    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        return TEXTS if request.item_id == FIRST_ITEM else ()


async def _cookie(api: ApiSetup, sub: str = OWNER) -> dict[str, str]:
    api.idp.add_user(sub, roles=(ROLE,))
    web = await api.auth.start_session(api.idp.login(sub), sub, None)
    return {"Cookie": f"{SESSION_COOKIE}={web.session_id}"}


async def test_an_active_session_gets_the_asked_items_suggestions(api: ApiSetup) -> None:
    cookie = await _cookie(api)
    session = await api.put(api.setup.later_state())
    async with client_for(api.authenticating_app(suggester=Fixed())) as client:
        response = await client.get(f"/account/sessions/{session.id}/suggestions", headers=cookie)

    assert response.status_code == 200
    assert response.json() == {"item_id": FIRST_ITEM, "suggestions": list(TEXTS)}


async def test_a_session_asking_nothing_yet_gets_none(api: ApiSetup) -> None:
    cookie = await _cookie(api)
    session = await api.put()
    async with client_for(api.authenticating_app(suggester=Fixed())) as client:
        response = await client.get(f"/account/sessions/{session.id}/suggestions", headers=cookie)

    assert response.status_code == 200
    assert response.json() == {"item_id": None, "suggestions": []}


async def test_without_a_login_is_401(api: ApiSetup) -> None:
    session = await api.put(api.setup.later_state())
    async with client_for(api.authenticating_app(suggester=Fixed())) as client:
        response = await client.get(f"/account/sessions/{session.id}/suggestions")

    assert response.status_code == 401
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_someone_elses_session_is_404(api: ApiSetup) -> None:
    cookie = await _cookie(api, "p2")
    session = await api.put(api.setup.later_state())
    async with client_for(api.authenticating_app(suggester=Fixed())) as client:
        response = await client.get(f"/account/sessions/{session.id}/suggestions", headers=cookie)

    assert response.status_code == 404
    assert "first answer" not in response.text


async def test_not_under_api_v1(api: ApiSetup) -> None:
    session = await api.put(api.setup.later_state(), owner=PatientId("p1"))
    app = api.app()
    async with client_for(app) as client:
        response = await client.get(f"/api/v1/sessions/{session.id}/suggestions")

    assert response.status_code == 404
    paths = set(app.openapi()["paths"])
    assert "/account/sessions/{session_id}/suggestions" in paths
    assert not any(path.startswith("/api/v1") and "suggestions" in path for path in paths)
