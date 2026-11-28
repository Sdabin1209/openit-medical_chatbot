"""SessionService starts, lists, summarises, draws and deletes sessions."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import pytest

from openit.adapters.questionnaire import read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.application.errors import SessionBusy, SessionNotFound
from openit.application.questionnaires import QuestionnaireService
from openit.application.sessions import SessionService
from openit.domain.ports import ReadQuestionnaire, UnitOfWorkFactory
from openit.domain.types import (
    PatientId,
    QuestionnaireContent,
    SavedValue,
    SessionState,
    SessionStatus,
    StoredSession,
    StoredTurn,
)
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
PATIENT = PatientId("patient")
OTHER = PatientId("other")


class SteppingClock:
    def __init__(self) -> None:
        self.current = NOW

    def now(self) -> datetime:
        return self.current


class Setup:
    def __init__(self) -> None:
        self.factory: UnitOfWorkFactory = memory_uow_factory()
        self.clock = SteppingClock()
        self.questionnaires = QuestionnaireService(
            self.factory, DataQuestionnaireReader(), self.clock
        )
        self.service = SessionService(self.factory, self.questionnaires, self.clock)
        self.read: ReadQuestionnaire
        self.version_id: int

    async def open(self) -> "Setup":
        files = read_questionnaire_dir(DIRECTORY)
        active = await self.questionnaires.activate(
            QuestionnaireContent(
                questionnaire_json=files.questionnaire_json,
                phrases_yaml=files.phrases_yaml,
                phrase_tables_yaml=files.phrase_tables_yaml,
            )
        )
        self.read, self.version_id = active.read, active.version_id
        return self

    async def put(
        self,
        owner: PatientId = PATIENT,
        saved: dict[str, SavedValue] | None = None,
        blank_reasons: dict[str, str] | None = None,
        updated_at: datetime = NOW,
        processing_since: datetime | None = None,
    ) -> StoredSession:
        q = self.read.questionnaire
        session = StoredSession(
            id=uuid4(),
            owner_id=owner,
            questionnaire_version_id=self.version_id,
            state=SessionState(
                questionnaire_url=q.url,
                questionnaire_version=q.version,
                saved=saved or {},
                blank_reasons=blank_reasons or {},
                last_reply="reply",
            ),
            turn_count=0,
            processing_token=uuid4() if processing_since else None,
            processing_since=processing_since,
            created_at=updated_at,
            updated_at=updated_at,
        )
        async with self.factory() as uow:
            await uow.sessions.add(session)
            await uow.commit()
        return session


async def test_start_opens_on_active_version() -> None:
    s = await Setup().open()

    summary = await s.service.start(PATIENT)

    q = s.read.questionnaire
    assert summary.status is SessionStatus.ACTIVE
    assert (summary.questionnaire_title, summary.questionnaire_version) == (q.title, q.version)
    assert (summary.created_at, summary.updated_at) == (NOW, NOW)
    async with s.factory() as uow:
        stored = await uow.sessions.get(summary.id)
    assert stored is not None
    assert stored.owner_id == PATIENT
    assert stored.questionnaire_version_id == s.version_id
    assert stored.turn_count == 0
    assert stored.state == SessionState(questionnaire_url=q.url, questionnaire_version=q.version)


async def test_list_only_own_newest_first() -> None:
    s = await Setup().open()
    old = await s.put(updated_at=NOW - timedelta(hours=1))
    new = await s.put(updated_at=NOW)
    await s.put(owner=OTHER)

    listed = await s.service.list(PATIENT)

    assert [item.id for item in listed] == [new.id, old.id]


async def test_foreign_session_not_found() -> None:
    s = await Setup().open()
    foreign = await s.put(owner=OTHER)

    for call in (
        s.service.summary(PATIENT, foreign.id),
        s.service.page(PATIENT, foreign.id),
        s.service.messages(PATIENT, foreign.id),
        s.service.delete(PATIENT, foreign.id),
        s.service.summary(PATIENT, uuid4()),
    ):
        with pytest.raises(SessionNotFound):
            await call
    async with s.factory() as uow:
        assert await uow.sessions.get(foreign.id) is not None


async def test_summary_carries_status_and_last_reply() -> None:
    s = await Setup().open()
    stored = await s.put()

    summary = await s.service.summary(PATIENT, stored.id)

    assert summary.id == stored.id
    assert summary.last_reply == "reply"
    assert summary.status is SessionStatus.ACTIVE


async def test_page_orders_items_and_marks_applicability() -> None:
    s = await Setup().open()
    stored = await s.put(saved={"Q4.answer": True, "Q6.answer": False})

    page = await s.service.page(PATIENT, stored.id)

    questionnaire = s.read.questionnaire
    assert [item.id for item in page.items] == [item.id for item in questionnaire.items]
    by_id = {item.id: item for item in page.items}
    assert by_id["Q4_1"].applicability == "enabled"
    assert by_id["Q6_1"].applicability == "not_applicable"
    assert by_id["Q5_1"].applicability == "parent_unanswered"
    assert by_id["Q4_1"].text == next(i.text for i in questionnaire.items if i.id == "Q4_1")
    assert [f.key for f in by_id["Q4_1"].fields] == [
        "Q4_1.status",
        "Q4_1.total_years",
        "Q4_1.daily_count",
        "Q4_1.years_since_quit",
    ]
    assert page.session_id == stored.id
    assert page.status is SessionStatus.ACTIVE
    assert not hasattr(page, "last_reply")


async def test_page_shows_display_and_blank_reason() -> None:
    s = await Setup().open()
    stored = await s.put(saved={"Q4.answer": True}, blank_reasons={"Q4_1.total_years": "unknown"})

    page = await s.service.page(PATIENT, stored.id)

    fields = {f.key: f for item in page.items for f in item.fields}
    answered = fields["Q4.answer"]
    assert answered.value is True
    assert answered.display == s.read.phrase_book.display("Q4.answer", True)
    assert answered.blank_reason is None
    blank = fields["Q4_1.total_years"]
    assert (blank.value, blank.display, blank.blank_reason) == (None, None, "unknown")


async def test_page_hides_fields_absent_from_version() -> None:
    s = await Setup().open()
    stored = await s.put(
        saved={"Gone.field": 1, "Q4.answer": True}, blank_reasons={"Gone.other": "unknown"}
    )

    page = await s.service.page(PATIENT, stored.id)

    keys = {f.key for item in page.items for f in item.fields}
    assert "Gone.field" not in keys
    assert "Gone.other" not in keys
    assert "Q4.answer" in keys


async def test_messages_in_seq_order() -> None:
    s = await Setup().open()
    stored = await s.put()
    async with s.factory() as uow:
        for seq, utterance in ((2, "second"), (1, None)):
            await uow.turns.add(
                StoredTurn(
                    session_id=stored.id,
                    seq=seq,
                    utterance=utterance,
                    reply=f"reply {seq}",
                    a_input=None,
                    a_output_raw=None,
                    b_input=None,
                    created_at=NOW + timedelta(seconds=seq),
                )
            )
        await uow.commit()

    messages = await s.service.messages(PATIENT, stored.id)

    assert [(m.seq, m.utterance, m.reply) for m in messages] == [
        (1, None, "reply 1"),
        (2, "second", "reply 2"),
    ]
    assert messages[1].created_at == NOW + timedelta(seconds=2)


async def test_delete_while_turn_running_is_busy() -> None:
    s = await Setup().open()
    stored = await s.put(processing_since=NOW - timedelta(seconds=10))

    with pytest.raises(SessionBusy):
        await s.service.delete(PATIENT, stored.id)

    async with s.factory() as uow:
        assert await uow.sessions.get(stored.id) is not None


async def test_delete_removes_session() -> None:
    s = await Setup().open()
    stored = await s.put(processing_since=NOW - timedelta(seconds=1000))
    async with s.factory() as uow:
        await uow.turns.add(
            StoredTurn(
                session_id=stored.id,
                seq=1,
                utterance=None,
                reply="r",
                a_input=None,
                a_output_raw=None,
                b_input=None,
                created_at=NOW,
            )
        )
        await uow.commit()

    await s.service.delete(PATIENT, stored.id)

    async with s.factory() as uow:
        assert await uow.sessions.get(stored.id) is None
        assert await uow.turns.list_for(stored.id) == []
