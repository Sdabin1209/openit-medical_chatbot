import json

import httpx
import pytest

from openit.domain.types import PatientId, SessionStatus
from tests.application.test_turns import NOW, violation
from tests.domain.turn.fakes import FakeCounselor, FakeInterpreter
from tests.interfaces.api.conftest import ApiSetup, client_for

pytestmark = pytest.mark.asyncio


def parse(response: httpx.Response) -> list[tuple[str, object]]:
    events: list[tuple[str, object]] = []
    for block in response.text.split("\n\n"):
        fields = dict(line.split(": ", 1) for line in block.splitlines() if ": " in line)
        if "event" in fields:
            events.append((fields["event"], json.loads(fields["data"])))
    return events


async def test_turn_stream_event_names_and_data(api: ApiSetup) -> None:
    session = await api.put()
    app = api.app(counselor=FakeCounselor(["안녕", "하세요"]))
    async with client_for(app) as client:
        response = await client.post(f"/api/v1/sessions/{session.id}/turns", json={})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    events = parse(response)
    names = [name for name, _ in events]
    assert names.count("token") >= 1
    assert names[-1] == "done"
    assert events[0] == ("token", {"text": "안녕"})
    assert events[-1] == ("done", {"reply": "안녕하세요", "status": "active"})


async def test_turn_busy_is_409_problem(api: ApiSetup) -> None:
    session = await api.put(processing_since=NOW)
    async with client_for(api.app()) as client:
        response = await client.post(f"/api/v1/sessions/{session.id}/turns", json={})
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_turn_1001_chars_is_422(api: ApiSetup) -> None:
    session = await api.put(api.setup.later_state(), turn_count=1)
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/turns", json={"utterance": "가" * 1001}
        )
    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_turn_on_ended_session_is_409(api: ApiSetup) -> None:
    state = api.setup.later_state().model_copy(update={"status": SessionStatus.ENDED})
    session = await api.put(state, turn_count=3)
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/turns", json={"utterance": "네"}
        )
    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_failed_turn_ends_with_error_event(api: ApiSetup) -> None:
    session = await api.put(api.setup.later_state(), turn_count=1)
    app = api.app(FakeInterpreter(violation(), violation()), FakeCounselor())
    async with client_for(app) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/turns", json={"utterance": "네"}
        )
    assert response.status_code == 200
    name, data = parse(response)[-1]
    assert name == "error"
    assert data == {
        "kind": "format_violation",
        "counted": True,
        "retryable": True,
        "failure_streak": 1,
        "status": "active",
    }


@pytest.mark.parametrize("prefix", ["/api/v1/sessions", "/account/sessions"])
async def test_out_of_date_turn_is_409_problem_on_both_mounts(api: ApiSetup, prefix: str) -> None:
    from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
    from tests.interfaces.api.conftest import ROLE

    api.idp.add_user("p1", roles=(ROLE,))
    if prefix.startswith("/api"):
        key = await api.api_keys.issue(PatientId("p1"), "k")
        headers = {"Authorization": f"Bearer {api.idp.key_token(key.client_id)}"}
    else:
        web = await api.auth.start_session(api.idp.login("p1"), "p1", None)
        headers = {"Cookie": f"{SESSION_COOKIE}={web.session_id}", CSRF_HEADER: web.csrf_token}
    session = await api.put(api.setup.later_state(), turn_count=2)
    path = f"{prefix}/{session.id}/turns"
    app = api.authenticating_app(FakeInterpreter(violation(), violation()), FakeCounselor())
    async with client_for(app) as client:
        stale = await client.post(path, json={"utterance": "네", "after_seq": 1}, headers=headers)
        current = await client.post(path, json={"utterance": "네", "after_seq": 2}, headers=headers)
        # Optional: a client that does not send it goes on working.
        without = await client.post(path, json={"utterance": "네"}, headers=headers)

    assert stale.status_code == 409
    assert stale.headers["content-type"].startswith("application/problem+json")
    assert stale.json()["type"] == "/problems/turn-out-of-date"
    assert (current.status_code, without.status_code) == (200, 200)


async def test_web_session_routes_use_cookie_and_csrf(api: ApiSetup) -> None:
    from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
    from tests.interfaces.api.conftest import ROLE

    api.idp.add_user("p1", roles=(ROLE,))
    web = await api.auth.start_session(api.idp.login("p1"), "p1", None)
    key = await api.api_keys.issue(PatientId("p1"), "k")
    bearer = {"Authorization": f"Bearer {api.idp.key_token(key.client_id)}"}
    session = await api.put()
    cookie = {"Cookie": f"{SESSION_COOKIE}={web.session_id}"}
    path = f"/account/sessions/{session.id}/turns"
    app = api.authenticating_app(counselor=FakeCounselor(["안녕", "하세요"]))
    async with client_for(app) as client:
        by_bearer = await client.post(path, json={}, headers=bearer)
        listed_by_bearer = await client.get("/account/sessions", headers=bearer)
        no_csrf = await client.post(path, json={}, headers=cookie)
        with_csrf = await client.post(
            path, json={}, headers={**cookie, CSRF_HEADER: web.csrf_token}
        )
        cookie_on_api = await client.post(
            f"/api/v1/sessions/{session.id}/turns", json={}, headers=cookie
        )

    assert by_bearer.status_code == 401
    assert listed_by_bearer.status_code == 401
    assert no_csrf.status_code == 403
    assert no_csrf.json()["type"] == "/problems/csrf"
    assert with_csrf.status_code == 200
    assert parse(with_csrf)[-1] == ("done", {"reply": "안녕하세요", "status": "active"})
    assert cookie_on_api.status_code == 401
