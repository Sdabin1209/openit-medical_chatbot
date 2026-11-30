from datetime import timedelta

import pytest

from openit.domain.types import PatientId
from tests.application.test_turns import NOW, next_no
from tests.domain.turn.fakes import FakeCounselor, FakeInterpreter
from tests.interfaces.api.conftest import ApiSetup, client_for

pytestmark = pytest.mark.asyncio


async def test_create_list_get_session(api: ApiSetup) -> None:
    async with client_for(api.app()) as client:
        created = await client.post("/api/v1/sessions")
        assert created.status_code == 201
        body = created.json()
        listed = await client.get("/api/v1/sessions")
        got = await client.get(f"/api/v1/sessions/{body['id']}")
    assert body["status"] == "active"
    assert listed.json() == [body]
    assert got.status_code == 200
    assert got.json() == body


async def test_foreign_session_is_404_problem(api: ApiSetup) -> None:
    mine = await api.put(owner=PatientId("p1"))
    async with client_for(api.app()) as client:
        for path in ("", "/questionnaire", "/messages"):
            response = await client.get(
                f"/api/v1/sessions/{mine.id}{path}", headers={"X-Test-Patient": "p2"}
            )
            assert response.status_code == 404
            assert response.headers["content-type"].startswith("application/problem+json")
        gone = await client.delete(f"/api/v1/sessions/{mine.id}", headers={"X-Test-Patient": "p2"})
        assert gone.status_code == 404
        assert (await client.get("/api/v1/sessions", headers={"X-Test-Patient": "p2"})).json() == []


async def test_questionnaire_page_has_items_and_no_reply(api: ApiSetup) -> None:
    session = await api.put()
    async with client_for(api.app()) as client:
        response = await client.get(f"/api/v1/sessions/{session.id}/questionnaire")
    page = response.json()
    assert response.status_code == 200
    assert set(page) == {
        "session_id",
        "status",
        "items",
        "title",
        "current_item",
        "sections",
        "progress",
    }
    assert [item["id"] for item in page["items"]] == [
        item.id for item in api.setup.read.questionnaire.items
    ]
    assert {"id", "text", "applicability", "fields"} <= set(page["items"][0])


async def test_messages_after_two_turns(api: ApiSetup) -> None:
    session = await api.put()
    app = api.app(FakeInterpreter(next_no()), FakeCounselor(["안녕"], ["네"]))
    async with client_for(app) as client:
        first = await client.post(f"/api/v1/sessions/{session.id}/turns", json={})
        api.setup.clock.current = NOW + timedelta(seconds=5)
        second = await client.post(
            f"/api/v1/sessions/{session.id}/turns", json={"utterance": "아니요"}
        )
        messages = await client.get(f"/api/v1/sessions/{session.id}/messages")
    assert first.status_code == second.status_code == 200
    rows = messages.json()
    assert [(m["seq"], m["utterance"], m["reply"]) for m in rows] == [
        (1, None, "안녕"),
        (2, "아니요", "네"),
    ]


async def test_delete_204_then_404(api: ApiSetup) -> None:
    session = await api.put()
    async with client_for(api.app()) as client:
        deleted = await client.delete(f"/api/v1/sessions/{session.id}")
        again = await client.get(f"/api/v1/sessions/{session.id}")
        malformed = await client.get("/api/v1/sessions/not-a-uuid")
    assert deleted.status_code == 204
    assert deleted.content == b""
    assert again.status_code == 404
    assert malformed.status_code == 422
