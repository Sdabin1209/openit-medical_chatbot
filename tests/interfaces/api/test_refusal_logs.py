"""Refused requests leave one log line each, with the kind and no identity (ASVS
16.3.2, 16.3.3; ruling R21; requirements §9)."""

import json

import pytest

from openit.application.auth import NewSession
from openit.domain.types import PatientId
from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
from openit.interfaces.logging import configure_logging
from tests.interfaces.api.conftest import ROLE, ApiSetup, client_for

pytestmark = pytest.mark.asyncio

ALICE = "alice-sub"
BOB = "bob-sub"
KEYS = "/account/api-keys"


async def _session(api: ApiSetup, sub: str) -> NewSession:
    api.idp.add_user(sub, roles=(ROLE,))
    return await api.auth.start_session(api.idp.login(sub), sub, None)


def _headers(session: NewSession) -> dict[str, str]:
    return {
        "Cookie": f"{SESSION_COOKIE}={session.session_id}",
        CSRF_HEADER: session.csrf_token,
    }


async def test_refused_requests_log_their_kind_only(
    api: ApiSetup, capsys: pytest.CaptureFixture[str]
) -> None:
    configure_logging()
    mine = await api.put()
    later = await api.put(api.setup.later_state(), turn_count=1)
    alice, bob = await _session(api, ALICE), await _session(api, BOB)
    keys = [await api.api_keys.issue(PatientId(ALICE), f"label-{n}") for n in range(5)]
    other = {"X-Test-Patient": "patient-two"}
    capsys.readouterr()

    async with client_for(api.app()) as client:
        responses = [
            # Another patient's questionnaire and key.
            await client.get(f"/api/v1/sessions/{mine.id}", headers=other),
            await client.delete(f"/api/v1/sessions/{mine.id}", headers=other),
            await client.post(f"/api/v1/sessions/{mine.id}/turns", json={}, headers=other),
            await client.delete(f"{KEYS}/{keys[0].client_id}", headers=_headers(bob)),
            # Input that fails validation, in the path, the body and the use case.
            await client.get("/api/v1/sessions/path-marker"),
            await client.post(KEYS, json={"label": "body\u0000marker"}, headers=_headers(bob)),
            await client.post(
                f"/api/v1/sessions/{later.id}/turns", json={"utterance": "가" * 1001}
            ),
            # The API-key limit.
            await client.post(KEYS, json={"label": "sixth"}, headers=_headers(alice)),
            # No such route or method: nobody's data was asked for, so nothing is logged.
            await client.get("/no-such-route"),
            await client.post("/healthz"),
        ]

    assert [r.status_code for r in responses] == [404, 404, 404, 404, 422, 422, 422, 409, 404, 405]
    text = capsys.readouterr().err
    lines = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    refused = [line for line in lines if str(line.get("error_kind", "")).startswith("refused:")]
    assert [line["error_kind"] for line in refused] == [
        *["refused:not_found"] * 4,
        *["refused:invalid_input"] * 3,
        "refused:key_limit",
    ]
    for line, response in zip(refused, responses, strict=False):
        assert set(line) == {"timestamp", "level", "event", "error_kind", "request_id"}
        assert (line["level"], line["event"]) == ("warning", "request refused")
        assert line["request_id"] == response.headers["x-request-id"]
    for private in (
        ALICE,
        BOB,
        "patient-two",
        str(mine.id),
        str(later.id),
        keys[0].client_id,
        "marker",
        "label-0",
        "sixth",
        "가가",
    ):
        assert private not in text
