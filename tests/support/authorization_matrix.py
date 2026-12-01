"""The authorization matrix (phase 5 design §13): every `/api/v1` and `/account` route,
and `/auth/session`, against every kind of caller who should not reach the owner's things.

The default suite runs it over the fake identity provider and the in-memory store
(tests/interfaces/api), the container suite over Keycloak and PostgreSQL (tests/e2e).
Both first check that the app has no protected route without a row here.
"""

from collections.abc import Mapping
from dataclasses import dataclass

import httpx
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts

from openit.interfaces.api.auth import CSRF_HEADER

# The 403 for "not approved"; a CSRF refusal is also 403 but says something else.
NOT_APPROVED = "이 기능을 쓸 권한이 없습니다."

# The columns of `EXPECTED`: no credential; another approved patient; a patient whose
# approval was revoked; and a user who was never approved.
#
# - "another" and "never" aim at the owner's questionnaire and key; "revoked" at their
#   own, made while still approved.
# - A never-approved user cannot have an API key, so what they can present to `/api/v1`
#   is their own token, which is no API credential: 401.
# - `/auth/session` skips approval (ruling R26): each session gets its own CSRF token,
#   so that it can log out.
ACTORS = ("none", "another", "revoked", "never")
EXPECTED: dict[tuple[str, str], tuple[int, int, int, int]] = {
    ("POST", "/api/v1/sessions"): (401, 201, 403, 401),
    ("GET", "/api/v1/sessions"): (401, 200, 403, 401),
    ("GET", "/api/v1/sessions/{session_id}"): (401, 404, 403, 401),
    ("DELETE", "/api/v1/sessions/{session_id}"): (401, 404, 403, 401),
    ("GET", "/api/v1/sessions/{session_id}/questionnaire"): (401, 404, 403, 401),
    ("GET", "/api/v1/sessions/{session_id}/messages"): (401, 404, 403, 401),
    ("POST", "/api/v1/sessions/{session_id}/turns"): (401, 404, 403, 401),
    ("POST", "/api/v1/sessions/{session_id}/revisit"): (401, 404, 403, 401),
    ("POST", "/account/sessions"): (401, 201, 403, 403),
    ("GET", "/account/sessions"): (401, 200, 403, 403),
    ("GET", "/account/sessions/{session_id}"): (401, 404, 403, 403),
    ("DELETE", "/account/sessions/{session_id}"): (401, 404, 403, 403),
    ("GET", "/account/sessions/{session_id}/questionnaire"): (401, 404, 403, 403),
    ("GET", "/account/sessions/{session_id}/messages"): (401, 404, 403, 403),
    ("POST", "/account/sessions/{session_id}/turns"): (401, 404, 403, 403),
    ("POST", "/account/sessions/{session_id}/revisit"): (401, 404, 403, 403),
    ("GET", "/account/sessions/{session_id}/suggestions"): (401, 404, 403, 403),
    ("GET", "/account/session"): (401, 200, 403, 403),
    ("POST", "/account/api-keys"): (401, 201, 403, 403),
    ("GET", "/account/api-keys"): (401, 200, 403, 403),
    ("DELETE", "/account/api-keys/{client_id}"): (401, 404, 403, 403),
    ("GET", "/auth/session"): (401, 200, 200, 200),
}
_REVISIT: dict[str, object] = {"item_id": "Q1.D01", "after_seq": 0}
_BODIES: dict[tuple[str, str], dict[str, object]] = {
    ("POST", "/api/v1/sessions/{session_id}/turns"): {},
    ("POST", "/account/sessions/{session_id}/turns"): {},
    ("POST", "/api/v1/sessions/{session_id}/revisit"): _REVISIT,
    ("POST", "/account/sessions/{session_id}/revisit"): _REVISIT,
    ("POST", "/account/api-keys"): {"label": "matrix"},
}


def protected_routes(app: FastAPI) -> set[tuple[str, str]]:
    """Every `(method, path)` under `/api/v1` and `/account`, and `/auth/session`, as
    the app routes them."""
    return {
        (method, route.path)
        for route in iter_route_contexts(app.routes)
        if route.path
        and (route.path.startswith(("/api/v1", "/account")) or route.path == "/auth/session")
        for method in route.methods or {"(any)"}
    }


@dataclass(frozen=True)
class Actor:
    """One caller: the client and headers for each kind of route, and the questionnaire
    and key they aim at."""

    browser: httpx.AsyncClient
    api: httpx.AsyncClient
    # What goes with `/api/v1` requests, and with `/account` requests.
    bearer: Mapping[str, str]
    web: Mapping[str, str]
    session_id: str
    client_id: str

    async def call(self, method: str, template: str) -> httpx.Response:
        path = template.format(session_id=self.session_id, client_id=self.client_id)
        body = _BODIES.get((method, template))
        if template.startswith("/api/v1"):
            return await self.api.request(method, path, json=body, headers=dict(self.bearer))
        return await self.browser.request(method, path, json=body, headers=dict(self.web))


async def run_matrix(
    actors: Mapping[str, Actor], owner: Actor
) -> dict[tuple[str, str], tuple[int, ...]]:
    """Call every route as every actor and return the statuses, in `ACTORS` order.

    On the way: every 403 is the "not approved" one, nothing of the owner's shows to
    anyone else, and afterwards the owner's questionnaire and only key are still there."""
    got: dict[tuple[str, str], tuple[int, ...]] = {}
    for method, template in EXPECTED:
        statuses: list[int] = []
        for name in ACTORS:
            response = await actors[name].call(method, template)
            statuses.append(response.status_code)
            where = (name, method, template)
            if response.status_code == 403:
                assert response.json()["detail"] == NOT_APPROVED, where
            assert owner.session_id not in response.text, where
            assert owner.client_id not in response.text, where
            assert owner.web[CSRF_HEADER] not in response.text, where
        got[method, template] = tuple(statuses)

    kept = await owner.call("GET", "/api/v1/sessions/{session_id}")
    assert kept.status_code == 200, kept.text
    keys = await owner.call("GET", "/account/api-keys")
    assert [key["client_id"] for key in keys.json()] == [owner.client_id]
    return got
