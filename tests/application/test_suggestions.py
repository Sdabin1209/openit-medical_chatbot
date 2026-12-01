"""SuggestionService asks the suggester for the item the session is asking."""

import asyncio
import json
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from openit.application.errors import SessionNotFound
from openit.application.suggestions import Suggestions, SuggestionService
from openit.domain.ports import SuggestionInput, UnitOfWorkFactory
from openit.domain.types import PatientId, SessionState, SessionStatus, StoredSession
from openit.interfaces.logging import configure_logging
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
PATIENT = PatientId("patient")
OTHER = PatientId("other")
URL = "https://openit.local/fhir/Questionnaire/q"
VERSION = "2.0.0"
TEXTS = ("first answer", "second answer")


class Recording:
    def __init__(self, texts: tuple[str, ...] = TEXTS) -> None:
        self.texts = texts
        self.requests: list[SuggestionInput] = []

    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        self.requests.append(request)
        return self.texts


class Raising:
    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        raise RuntimeError(f"broke on {request.state.saved}")


class Sleeping:
    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        await asyncio.sleep(10)
        return TEXTS


async def put(
    factory: UnitOfWorkFactory,
    owner: PatientId = PATIENT,
    status: SessionStatus = SessionStatus.ACTIVE,
    current_item: str | None = "Q4",
) -> StoredSession:
    session = StoredSession(
        id=uuid4(),
        owner_id=owner,
        questionnaire_version_id=1,
        state=SessionState(
            questionnaire_url=URL,
            questionnaire_version=VERSION,
            saved={"Q1.D01": "secret-value"},
            current_item=current_item,
            status=status,
        ),
        turn_count=3,
        processing_token=None,
        processing_since=None,
        created_at=NOW,
        updated_at=NOW,
    )
    async with factory() as uow:
        await uow.sessions.add(session)
        await uow.commit()
    return session


async def test_asks_for_the_current_item_of_the_sessions_questionnaire() -> None:
    factory, suggester = memory_uow_factory(), Recording()
    session = await put(factory)

    got = await SuggestionService(factory, suggester).for_session(PATIENT, session.id)

    assert got == Suggestions(item_id="Q4", suggestions=list(TEXTS))
    assert suggester.requests == [
        SuggestionInput(
            questionnaire_url=URL,
            questionnaire_version=VERSION,
            item_id="Q4",
            state=session.state,
        )
    ]


@pytest.mark.parametrize("session_id", ["foreign", "missing"])
async def test_someone_elses_or_a_missing_session_is_not_found(session_id: str) -> None:
    factory, suggester = memory_uow_factory(), Recording()
    foreign = await put(factory, owner=OTHER)
    target = foreign.id if session_id == "foreign" else UUID(int=7)

    with pytest.raises(SessionNotFound):
        await SuggestionService(factory, suggester).for_session(PATIENT, target)
    assert suggester.requests == []


@pytest.mark.parametrize(
    "status", [SessionStatus.ENDED, SessionStatus.ABORTED, SessionStatus.CLOSED]
)
async def test_a_session_that_is_not_active_has_none(status: SessionStatus) -> None:
    factory, suggester = memory_uow_factory(), Recording()
    session = await put(factory, status=status)

    got = await SuggestionService(factory, suggester).for_session(PATIENT, session.id)

    assert got == Suggestions(item_id=None, suggestions=[])
    assert suggester.requests == []


async def test_no_item_asked_yet_has_none() -> None:
    factory, suggester = memory_uow_factory(), Recording()
    session = await put(factory, current_item=None)

    got = await SuggestionService(factory, suggester).for_session(PATIENT, session.id)

    assert got == Suggestions(item_id=None, suggestions=[])
    assert suggester.requests == []


async def test_a_suggester_that_raises_gives_none_and_one_log_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()
    factory = memory_uow_factory()
    session = await put(factory)

    got = await SuggestionService(factory, Raising()).for_session(PATIENT, session.id)

    assert got == Suggestions(item_id="Q4", suggestions=[])
    lines = [json.loads(line) for line in capsys.readouterr().err.splitlines()]
    assert [
        (line["level"], line["event"], line["session_id"], line["error_kind"]) for line in lines
    ] == [("warning", "suggestions failed", str(session.id), "suggester:RuntimeError")]
    assert "secret-value" not in json.dumps(lines)


async def test_a_suggester_past_the_time_limit_gives_none() -> None:
    factory = memory_uow_factory()
    session = await put(factory)
    service = SuggestionService(factory, Sleeping(), timeout_seconds=0.05)

    async with asyncio.timeout(2):
        got = await service.for_session(PATIENT, session.id)

    assert got == Suggestions(item_id="Q4", suggestions=[])
