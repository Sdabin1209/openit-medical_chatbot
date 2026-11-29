"""The whole service without models (phase 4 design §13, §15.18).

The real app from `create_app` runs in process over ASGI, against a PostgreSQL container
and two fake OpenAI-compatible servers standing in for vLLM A and B. Only the patient
dependency is swapped. A's replies are the phase 2 scripts' outputs, built from the
questionnaire data's own keys and codes (Q80); B's replies are short fixed texts the
framework never reads.
"""

import dataclasses
import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import yaml
from fastapi import Header
from limits import RateLimitItemPerMinute
from limits.storage import MemoryStorage
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import create_async_engine

from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.domain.ports import UnitOfWorkFactory
from openit.domain.types import PatientId
from openit.interfaces.api.app import create_app
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.settings import AppSettings
from tests.domain.turn.fakes import NATIONAL_DIR, load_national
from tests.domain.turn.scripts import (
    REPLY_TOKENS,
    UTTERANCE,
    Turn,
    all_yes,
    answered,
    next_turn,
    scripted_saves,
)
from tests.support.fake_openai import FakeOpenAIServer, FakeReply

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ROOT = Path(__file__).resolve().parents[2]
PROMPTS_DIR = ROOT / "model-prompts" / "national-health-screening-1118"
NATIONAL = load_national().questionnaire
PATIENT = PatientId("p1")
# The engine's first item; the first turn asks it, so the second turn answers it.
FIRST_ANSWER = next_turn(
    "Q1.D01", *(answered(field.key, False) for field in NATIONAL.item("Q1.D01").fields)
)
BROKEN_JSON = "{not json"
# The patient dependency is swapped, so the identity provider is never reached:
# nothing listens on port 1.
UNREACHED_IDP = "http://127.0.0.1:1"


async def _patient(x_test_patient: str = Header(default=PATIENT)) -> PatientId:
    return PatientId(x_test_patient)


@dataclass(frozen=True)
class Event:
    name: str
    data: dict[str, Any]


def _events(body: str) -> list[Event]:
    """The SSE frames of a buffered response body; comment lines (pings) are skipped."""
    events: list[Event] = []
    for frame in body.replace("\r\n", "\n").split("\n\n"):
        name, data = None, []
        for line in frame.split("\n"):
            if line.startswith("event:"):
                name = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data.append(line.removeprefix("data:").strip())
        if name is not None:
            events.append(Event(name, json.loads("\n".join(data))))
    return events


@dataclass(frozen=True)
class Models:
    a: FakeOpenAIServer
    b: FakeOpenAIServer

    def queue_turn(self, turn: Turn | None) -> None:
        """One successful turn: A's scripted output (none on the first turn), then B."""
        if turn is not None:
            self.a.queue(FakeReply(chunks=[turn.output.model_dump_json()]))
        self.b.queue(FakeReply(chunks=list(REPLY_TOKENS)))

    def asked(self, request: int) -> str:
        """The item A was asked about in its `request`-th call."""
        content = self.a.requests[request]["messages"][1]["content"]
        return str(json.loads(content)["question_id"])


@asynccontextmanager
async def _models() -> AsyncIterator[Models]:
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        yield Models(a, b)


def _settings(database_url: str, models: Models, questionnaire_dir: Path) -> AppSettings:
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=SecretStr(database_url),
        questionnaire_dir=questionnaire_dir,
        prompts_dir=PROMPTS_DIR,
        vllm_a_url=models.a.base_url,
        vllm_b_url=models.b.base_url,
        keycloak_public_url=UNREACHED_IDP,
        keycloak_internal_url=UNREACHED_IDP,
        web_client_secret=SecretStr("test-web-secret"),
        backend_client_secret=SecretStr("test-backend-secret"),
        public_base_url="http://test",
        session_secret=SecretStr("test-session-secret"),
        address_limits="on",
    )


@asynccontextmanager
async def _running(
    settings: AppSettings, rate_limits: RateLimits | None = None
) -> AsyncIterator[httpx.AsyncClient]:
    """The app started through its lifespan, and a client for it; both closed on exit.
    `rate_limits` replaces the production limits."""
    app = create_app(settings, patient_dependency=_patient)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client,
    ):
        if rate_limits is not None:
            app.state.services = dataclasses.replace(app.state.services, rate_limits=rate_limits)
        yield client


@asynccontextmanager
async def _database(database_url: str) -> AsyncIterator[UnitOfWorkFactory]:
    engine = create_async_engine(database_url)
    try:
        yield sql_uow_factory(engine)
    finally:
        await engine.dispose()


def _variant(tmp_path: Path, *, url: str = NATIONAL.url, version: str = NATIONAL.version) -> Path:
    """The national questionnaire with its url and version changed in all three files,
    as the operator must (the loader checks that they match)."""
    directory = tmp_path / "questionnaire"
    directory.mkdir()
    for source in NATIONAL_DIR.iterdir():
        text = source.read_text(encoding="utf-8")
        edited = (
            text.replace(NATIONAL.url, url)
            .replace(f'"version": "{NATIONAL.version}"', f'"version": "{version}"')
            .replace(f"version: {NATIONAL.version}", f"version: {version}")
        )
        (directory / source.name).write_text(edited, encoding="utf-8")
    return directory


async def _start(client: httpx.AsyncClient) -> UUID:
    response = await client.post("/api/v1/sessions")
    assert response.status_code == 201, response.text
    return UUID(response.json()["id"])


async def _post_turn(
    client: httpx.AsyncClient, session_id: UUID, utterance: str | None
) -> httpx.Response:
    body = {} if utterance is None else {"utterance": utterance}
    return await client.post(f"/api/v1/sessions/{session_id}/turns", json=body)


async def _turn(client: httpx.AsyncClient, session_id: UUID, utterance: str | None) -> Event:
    """Run one turn and return its final event, `done` or `error`."""
    response = await _post_turn(client, session_id, utterance)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("text/event-stream")
    events = _events(response.text)
    assert events, response.text
    assert events[-1].name in {"done", "error"}, events
    return events[-1]


async def _done(client: httpx.AsyncClient, session_id: UUID, utterance: str | None) -> str:
    """Run one turn that must succeed; return the session status it reports."""
    final = await _turn(client, session_id, utterance)
    assert final.name == "done", final
    assert final.data["reply"] == "".join(REPLY_TOKENS)
    return str(final.data["status"])


def _hidden_without_save(saves: dict[str, Any]) -> set[str]:
    words = yaml.safe_load((NATIONAL_DIR / "phrases.yaml").read_text(encoding="utf-8"))["page"]
    return {
        key
        for key, layout in words["fields"].items()
        if layout.get("hidden_when_empty") and key not in saves
    }


def _page_fields(page: dict[str, Any]) -> dict[str, tuple[Any, Any]]:
    return {
        field["key"]: (field["value"], field["blank_reason"])
        for item in page["items"]
        for field in item["fields"]
    }


async def test_full_questionnaire_to_end(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    script: Sequence[Turn] = all_yes(NATIONAL)
    # The whole questionnaire runs in seconds here, faster than a patient's turn limit.
    unhurried = RateLimits(MemoryStorage(), {"turn": RateLimitItemPerMinute(len(script) + 1)})
    async with (
        _models() as models,
        _running(_settings(postgres_url, models, NATIONAL_DIR), unhurried) as client,
    ):
        session_id = await _start(client)
        models.queue_turn(None)
        for turn in script:
            models.queue_turn(turn)

        status = await _done(client, session_id, None)
        turns = 1
        # A bug that never ends the session fails here instead of hanging the test.
        while status == "active" and turns <= len(script):
            status = await _done(client, session_id, UTTERANCE)
            turns += 1

        assert status == "ended"
        assert turns == len(script) + 1
        # The framework asked A about each item in the questionnaire's own order.
        assert [models.asked(i) for i in range(len(models.a.requests))] == [
            turn.asked for turn in script
        ]
        assert len(models.b.requests) == turns

        page = (await client.get(f"/api/v1/sessions/{session_id}/questionnaire")).json()
        messages = (await client.get(f"/api/v1/sessions/{session_id}/messages")).json()
        summary = (await client.get(f"/api/v1/sessions/{session_id}")).json()

    assert page["status"] == "ended"
    assert {item["applicability"] for item in page["items"]} == {"enabled"}
    saves = scripted_saves(script)
    # A field the page shows only with content stays out of it when nothing was saved.
    hidden = _hidden_without_save(saves)
    assert _page_fields(page) == {
        field.key: (saves.get(field.key), None)
        for item in NATIONAL.items
        for field in item.fields
        if field.key not in hidden
    }
    for item in page["items"]:
        # Every item got an answer, and every saved value has its display text.
        assert any(field["value"] is not None for field in item["fields"]), item["id"]
        for field in item["fields"]:
            assert (field["display"] is None) == (field["value"] is None), field
    assert len(messages) == turns
    assert [m["seq"] for m in messages] == list(range(1, turns + 1))
    assert messages[0]["utterance"] is None
    assert {m["utterance"] for m in messages[1:]} == {UTTERANCE}
    assert summary["status"] == "ended"


async def test_restart_mid_turn_resumes_from_saved_state(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    async with _models() as models, _database(postgres_url) as factory:
        settings = _settings(postgres_url, models, NATIONAL_DIR)
        async with _running(settings) as client:
            session_id = await _start(client)
            models.queue_turn(None)
            assert await _done(client, session_id, None) == "active"

        # Ruling R17: the process dies mid-turn, leaving a fresh lease nobody releases.
        async with factory() as uow:
            now = datetime.now(UTC)
            stale_before = now - timedelta(seconds=settings.stale_lock_seconds)
            assert await uow.sessions.try_lock(session_id, PATIENT, uuid4(), now, stale_before)
            await uow.commit()

        async with _running(settings) as client:
            async with factory() as uow:
                stored = await uow.sessions.get(session_id)
            assert stored is not None
            assert (stored.processing_token, stored.processing_since) == (None, None)
            assert stored.turn_count == 1

            models.queue_turn(FIRST_ANSWER)
            assert await _done(client, session_id, UTTERANCE) == "active"
            messages = (await client.get(f"/api/v1/sessions/{session_id}/messages")).json()

    # The turn after the restart answered the item the saved state was asking.
    assert models.asked(0) == FIRST_ANSWER.asked
    assert [m["seq"] for m in messages] == [1, 2]


async def test_new_version_continues_session(postgres_url: str, tmp_path: Path) -> None:
    await upgrade_to_head(postgres_url)
    new_version = "1.4.0"
    assert NATIONAL.version != new_version
    async with _models() as models:
        async with _running(_settings(postgres_url, models, NATIONAL_DIR)) as client:
            session_id = await _start(client)
            models.queue_turn(None)
            assert await _done(client, session_id, None) == "active"

        bumped = _variant(tmp_path, version=new_version)
        async with _running(_settings(postgres_url, models, bumped)) as client:
            summary = (await client.get(f"/api/v1/sessions/{session_id}")).json()
            models.queue_turn(FIRST_ANSWER)
            status = await _done(client, session_id, UTTERANCE)

    assert summary["status"] == "active"
    assert summary["questionnaire_version"] == new_version
    assert status == "active"
    assert models.asked(0) == FIRST_ANSWER.asked


async def test_other_questionnaire_closes_session(postgres_url: str, tmp_path: Path) -> None:
    await upgrade_to_head(postgres_url)
    async with _models() as models:
        async with _running(_settings(postgres_url, models, NATIONAL_DIR)) as client:
            session_id = await _start(client)
            models.queue_turn(None)
            assert await _done(client, session_id, None) == "active"

        other = _variant(tmp_path, url=f"{NATIONAL.url}-other")
        async with _running(_settings(postgres_url, models, other)) as client:
            summary = (await client.get(f"/api/v1/sessions/{session_id}")).json()
            page = await client.get(f"/api/v1/sessions/{session_id}/questionnaire")
            refused = await _post_turn(client, session_id, UTTERANCE)

    assert summary["status"] == "closed"
    assert summary["questionnaire_version"] == NATIONAL.version
    assert page.status_code == 200
    assert page.json()["status"] == "closed"
    assert refused.status_code == 409
    assert refused.headers["content-type"].startswith("application/problem+json")
    assert models.a.requests == []


async def test_deleting_session_removes_its_records(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    async with (
        _models() as models,
        _database(postgres_url) as factory,
        _running(_settings(postgres_url, models, NATIONAL_DIR)) as client,
    ):
        session_id = await _start(client)
        models.queue_turn(None)
        assert await _done(client, session_id, None) == "active"
        # A breaks the format twice: the one retry fails too, so the turn fails and both
        # outputs are stored as model errors.
        models.a.queue(FakeReply(chunks=[BROKEN_JSON]), FakeReply(chunks=[BROKEN_JSON]))
        failed = await _turn(client, session_id, UTTERANCE)
        assert failed.name == "error"
        assert failed.data["kind"] == "format_violation"
        assert (failed.data["counted"], failed.data["status"]) == (True, "active")

        async with factory() as uow:
            errors = await uow.model_errors.list(session_id=session_id)
            turns = await uow.turns.list_for(session_id)
        assert [e.raw_output for e in errors] == [BROKEN_JSON, BROKEN_JSON]
        assert len(turns) == 1

        deleted = await client.delete(f"/api/v1/sessions/{session_id}")
        gone = await client.get(f"/api/v1/sessions/{session_id}")

        async with factory() as uow:
            session = await uow.sessions.get(session_id)
            errors = await uow.model_errors.list(session_id=session_id)
            turns = await uow.turns.list_for(session_id)

    assert deleted.status_code == 204
    assert gone.status_code == 404
    assert session is None
    assert errors == []
    assert turns == []
