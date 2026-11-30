import json

import httpx
import pytest

from openit.domain.ports import CounselorError
from openit.domain.types import FailureKind, PatientId, SessionStatus
from tests.application.test_questionnaires import _content as questionnaire_content
from tests.application.test_turns import (
    FIRST_ITEM,
    NOW,
    SECOND_ITEM,
    finished_first,
    violation,
)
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


# --- revisit (Q97) ---------------------------------------------------------------------


async def _bearer(api: ApiSetup) -> dict[str, str]:
    from tests.interfaces.api.conftest import ROLE

    api.idp.add_user("p1", roles=(ROLE,))
    key = await api.api_keys.issue(PatientId("p1"), "k")
    return {"Authorization": f"Bearer {api.idp.key_token(key.client_id)}"}


async def _web(api: ApiSetup) -> dict[str, str]:
    from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE
    from tests.interfaces.api.conftest import ROLE

    api.idp.add_user("p1", roles=(ROLE,))
    web = await api.auth.start_session(api.idp.login("p1"), "p1", None)
    return {"Cookie": f"{SESSION_COOKIE}={web.session_id}", CSRF_HEADER: web.csrf_token}


@pytest.mark.parametrize("prefix", ["/api/v1/sessions", "/account/sessions"])
async def test_revisit_streams_like_a_turn_on_both_mounts(api: ApiSetup, prefix: str) -> None:
    headers = await (_bearer(api) if prefix.startswith("/api") else _web(api))
    state = finished_first(api.setup, SessionStatus.ENDED)
    session = await api.put(state, turn_count=4)
    app = api.authenticating_app(FakeInterpreter(), FakeCounselor(["다시 ", "여쭐게요."]))
    async with client_for(app) as client:
        response = await client.post(
            f"{prefix}/{session.id}/revisit",
            json={"item_id": FIRST_ITEM, "after_seq": 4},
            headers=headers,
        )
        messages = await client.get(f"{prefix}/{session.id}/messages", headers=headers)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert parse(response) == [
        ("token", {"text": "다시 "}),
        ("token", {"text": "여쭐게요."}),
        ("done", {"reply": "다시 여쭐게요.", "status": "active"}),
    ]
    (message,) = messages.json()
    assert message["seq"] == 5
    assert message["utterance"] == api.setup.read.phrase_book.revisit_utterance(FIRST_ITEM)


@pytest.mark.parametrize(
    "item_id", [SECOND_ITEM, "Q3", "Q99"], ids=["current", "unreached", "unknown"]
)
async def test_revisit_of_an_item_not_revisitable_is_409_naming_it(
    api: ApiSetup, item_id: str
) -> None:
    session = await api.put(finished_first(api.setup, SessionStatus.ACTIVE), turn_count=4)
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit", json={"item_id": item_id, "after_seq": 4}
        )

    assert response.status_code == 409
    assert response.headers["content-type"].startswith("application/problem+json")
    problem = response.json()
    assert problem["type"] == "/problems/item-not-revisitable"
    assert problem["item_id"] == item_id
    assert (await api.setup.stored(session.id)).processing_token is None


async def test_revisit_from_a_stale_page_is_409_out_of_date(api: ApiSetup) -> None:
    session = await api.put(finished_first(api.setup, SessionStatus.ENDED), turn_count=4)
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit", json={"item_id": FIRST_ITEM, "after_seq": 3}
        )

    assert response.status_code == 409
    assert response.json()["type"] == "/problems/turn-out-of-date"
    stored = await api.setup.stored(session.id)
    assert (stored.state, stored.processing_token) == (session.state, None)


async def test_revisit_while_a_turn_runs_is_409_busy(api: ApiSetup) -> None:
    state = finished_first(api.setup, SessionStatus.ACTIVE)
    session = await api.put(state, turn_count=4, processing_since=NOW)
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit", json={"item_id": FIRST_ITEM, "after_seq": 4}
        )

    assert response.status_code == 409
    assert response.json()["type"] == "/problems/session-busy"


async def test_revisit_of_another_patients_session_is_404(api: ApiSetup) -> None:
    session = await api.put(finished_first(api.setup, SessionStatus.ENDED), turn_count=4)
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit",
            json={"item_id": FIRST_ITEM, "after_seq": 4},
            headers={"X-Test-Patient": "p2"},
        )

    assert response.status_code == 404
    assert response.json()["type"] == "/problems/session-not-found"
    assert (await api.setup.stored(session.id)).processing_token is None


async def test_revisit_of_an_aborted_session_is_409_not_active(api: ApiSetup) -> None:
    state = finished_first(api.setup, SessionStatus.ENDED)
    session = await api.put(state.model_copy(update={"status": SessionStatus.ABORTED}))
    async with client_for(api.app()) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit", json={"item_id": FIRST_ITEM, "after_seq": 0}
        )

    assert response.status_code == 409
    assert response.json()["type"] == "/problems/session-not-active"


@pytest.mark.parametrize(
    "body",
    [
        {"item_id": FIRST_ITEM},
        {"after_seq": 4},
        {"item_id": "Q" * 101, "after_seq": 4},
        {"item_id": FIRST_ITEM, "after_seq": -1},
    ],
    ids=["no-after-seq", "no-item", "long-item", "negative-after-seq"],
)
async def test_revisit_body_needs_an_item_and_after_seq(
    api: ApiSetup, body: dict[str, object]
) -> None:
    session = await api.put(finished_first(api.setup, SessionStatus.ENDED), turn_count=4)
    async with client_for(api.app()) as client:
        response = await client.post(f"/api/v1/sessions/{session.id}/revisit", json=body)

    assert response.status_code == 422
    assert response.json()["type"] == "/problems/invalid-request"


async def test_failed_revisit_on_an_ended_session_reports_it_uncounted(api: ApiSetup) -> None:
    state = finished_first(api.setup, SessionStatus.ENDED, failure_streak=2)
    session = await api.put(state, turn_count=4)
    app = api.app(counselor=FakeCounselor([CounselorError(FailureKind.SERVER_ERROR)]))
    async with client_for(app) as client:
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit", json={"item_id": FIRST_ITEM, "after_seq": 4}
        )

    assert response.status_code == 200
    assert parse(response)[-1] == (
        "error",
        {
            "kind": "server_error",
            "counted": False,
            "retryable": True,
            "failure_streak": 2,
            "status": "ended",
        },
    )
    stored = await api.setup.stored(session.id)
    assert (stored.state, stored.turn_count) == (state, 4)


async def test_page_view_marks_the_revisitable_items(api: ApiSetup) -> None:
    session = await api.put(finished_first(api.setup, SessionStatus.ACTIVE), turn_count=4)
    async with client_for(api.app()) as client:
        response = await client.get(f"/api/v1/sessions/{session.id}/questionnaire")

    items = response.json()["items"]
    assert [item["id"] for item in items if item["revisitable"]] == [FIRST_ITEM]
    (first,) = [item for item in items if item["id"] == FIRST_ITEM]
    assert first["revisit_utterance"] == api.setup.read.phrase_book.revisit_utterance(FIRST_ITEM)
    assert {item["revisit_utterance"] for item in items if item["id"] != FIRST_ITEM} == {None}


async def test_revisit_on_the_web_mount_needs_the_csrf_header(api: ApiSetup) -> None:
    from openit.interfaces.api.auth import CSRF_HEADER

    headers = await _web(api)
    session = await api.put(finished_first(api.setup, SessionStatus.ENDED), turn_count=4)
    body = {"item_id": FIRST_ITEM, "after_seq": 4}
    path = f"/account/sessions/{session.id}/revisit"
    async with client_for(api.authenticating_app()) as client:
        response = await client.post(
            path, json=body, headers={k: v for k, v in headers.items() if k != CSRF_HEADER}
        )

    assert response.status_code == 403
    assert response.json()["type"] == "/problems/csrf"
    stored = await api.setup.stored(session.id)
    assert (stored.state, stored.processing_token) == (session.state, None)


async def test_revisit_of_a_questionnaire_no_longer_active_is_409_naming_the_item(
    api: ApiSetup,
) -> None:
    session = await api.put(finished_first(api.setup, SessionStatus.ENDED), turn_count=4)
    newer = await api.setup.questionnaires.activate(questionnaire_content(version="9.9.9"))
    api.setup.read = newer.read  # the service runs on the active version, as after a restart
    async with client_for(api.app()) as client:
        page = await client.get(f"/api/v1/sessions/{session.id}/questionnaire")
        response = await client.post(
            f"/api/v1/sessions/{session.id}/revisit", json={"item_id": FIRST_ITEM, "after_seq": 4}
        )

    assert [item["id"] for item in page.json()["items"] if item["revisitable"]] == []
    assert response.status_code == 409
    assert response.json()["type"] == "/problems/item-not-revisitable"
    assert response.json()["item_id"] == FIRST_ITEM


async def test_the_revisit_route_documents_its_body_refusals_and_reactivation(
    api: ApiSetup,
) -> None:
    paths = api.authenticating_app().openapi()["paths"]
    for prefix in ("/api/v1/sessions", "/account/sessions"):
        description = paths[f"{prefix}/{{session_id}}/revisit"]["post"]["description"]
        for words in (
            "item_id",
            "after_seq",
            "required",
            "/problems/item-not-revisitable",
            "409",
            "`ended`",
            "`active`",
        ):
            assert words in description, (prefix, words)
