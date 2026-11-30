"""SessionService starts, lists, summarises, draws and deletes sessions."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from openit.adapters.questionnaire import read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.application.errors import SessionBusy, SessionNotFound
from openit.application.questionnaires import QuestionnaireService
from openit.application.sessions import SessionService
from openit.domain.ports import QuestionnaireReader, ReadQuestionnaire, UnitOfWorkFactory
from openit.domain.types import (
    PatientId,
    QuestionnaireContent,
    SavedValue,
    SessionState,
    SessionStatus,
    StoredSession,
    StoredTurn,
    ValueKind,
)
from tests.application.test_questionnaires import _content as questionnaire_content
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
    def __init__(self, reader: QuestionnaireReader | None = None) -> None:
        self.factory: UnitOfWorkFactory = memory_uow_factory()
        self.clock = SteppingClock()
        self.questionnaires = QuestionnaireService(
            self.factory, reader or DataQuestionnaireReader(), self.clock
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
        status: SessionStatus = SessionStatus.ACTIVE,
        current_item: str | None = None,
        closed: frozenset[str] = frozenset(),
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
                status=status,
                current_item=current_item,
                closed=closed,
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


async def _fields(s: Setup, **put: Any) -> dict[str, Any]:
    stored = await s.put(**put)
    page = await s.service.page(PATIENT, stored.id)
    return {f.key: f for item in page.items for f in item.fields}


async def test_page_view_has_sections_prefixes_and_options() -> None:
    s = await Setup().open()
    stored = await s.put(saved={"Q4.answer": True, "Q4_1.status": "current"})

    page = await s.service.page(PATIENT, stored.id)

    q = s.read.questionnaire
    assert page.title == q.title
    assert page.current_item is None
    assert [section.id for section in page.sections] == [section.id for section in q.sections]
    first = page.sections[0]
    assert first.entries[0].type == "note"
    assert first.entries[1].type == "item"
    assert first.entries[1].item_id == q.sections[0].entries[1].item_id
    by_id = {item.id: item for item in page.items}
    assert by_id["Q4_1"].prefix == q.item("Q4_1").prefix
    assert by_id["Q4_1"].applicability_text is None
    fields = {f.key: f for item in page.items for f in item.fields}
    status = fields["Q4_1.status"]
    assert status.label == q.field("Q4_1.status").text
    assert status.kind is ValueKind.CHOICE
    assert [(o.code, o.display) for o in status.options] == [
        (c.code, c.display) for c in q.field("Q4_1.status").choices
    ]
    assert [o.code for o in status.options if o.selected] == ["current"]
    answer = fields["Q4.answer"]
    assert [(o.code, o.display, o.selected) for o in answer.options] == [
        ("true", "예", True),
        ("false", "아니요", False),
    ]
    assert fields["Q4_1.total_years"].blanks == [""]
    grouped = fields["Q7_1[soju].amount"]
    assert grouped.group is not None
    assert (grouped.group.id, grouped.group.label) == ("Q7_1[soju]", "소주")
    assert fields["Q4.answer"].group is None


async def test_not_applicable_items_send_no_values() -> None:
    s = await Setup().open()
    fields = await _fields(
        s,
        saved={"Q4.answer": False, "Q4_1.status": "current", "Q4_1.total_years": 3},
        blank_reasons={"Q4_1.daily_count": "UNCERTAIN"},
    )

    for key in ("Q4_1.status", "Q4_1.total_years", "Q4_1.daily_count"):
        field = fields[key]
        assert (field.value, field.display, field.blank_reason, field.blank_reason_text) == (
            None,
            None,
            None,
            None,
        )
        assert not any(o.selected for o in field.options)
        assert field.blanks == []
    stored_page = await _item_texts(s)
    assert stored_page["Q6_1"] == "해당 없음"
    assert stored_page["Q5_1"] == "앞 문항 답 없음"


async def _item_texts(s: Setup) -> dict[str, str | None]:
    stored = await s.put(saved={"Q6.answer": False})
    page = await s.service.page(PATIENT, stored.id)
    return {item.id: item.applicability_text for item in page.items}


@pytest.mark.parametrize(
    ("value", "blanks"),
    [
        (90, ["1", "30"]),
        (45, ["0", "45"]),
        (120, ["2", "0"]),
        (90.3, ["1", "30.3"]),
        (None, ["", ""]),
    ],
)
async def test_split_blanks(value: SavedValue | None, blanks: list[str]) -> None:
    s = await Setup().open()
    saved: dict[str, SavedValue] = {"Q8_1.days": 3}
    if value is not None:
        saved["Q8_2.duration_minutes"] = value

    fields = await _fields(s, saved=saved)

    assert fields["Q8_2.duration_minutes"].blanks == blanks


async def test_hidden_field_appears_only_with_value_or_reason() -> None:
    s = await Setup().open()
    assert "Q7_1.amount" not in await _fields(s)
    drinks: dict[str, SavedValue] = {"Q7.frequency": 3, "Q7.does_not_drink": False}
    assert "Q7_1.amount" in await _fields(s, saved={**drinks, "Q7_1.amount": 2})
    assert "Q7_1.unit" in await _fields(s, saved=drinks, blank_reasons={"Q7_1.unit": "UNCERTAIN"})
    assert "Q7_1.unit" not in await _fields(s, saved=drinks)


async def test_blank_reason_text() -> None:
    s = await Setup().open()
    fields = await _fields(
        s,
        saved={"Q4.answer": True},
        blank_reasons={"Q4_1.total_years": "REQUEST_SKIP", "Q4_1.daily_count": "WHAT"},
    )

    assert fields["Q4_1.total_years"].blank_reason_text == "나중에"
    assert fields["Q4_1.daily_count"].blank_reason == "WHAT"
    assert fields["Q4_1.daily_count"].blank_reason_text is None


async def test_list_and_page_work_for_a_version_without_page() -> None:
    s = await Setup().open()
    stored = await s.put(saved={"Q4.answer": True}, blank_reasons={"Q4_1.total_years": "UNCERTAIN"})
    read = await s.questionnaires.version(s.version_id)
    bare = replace(read, page=None)
    s.questionnaires.version = AsyncMock(return_value=bare)  # type: ignore[method-assign]

    listed = await s.service.list(PATIENT)
    page = await s.service.page(PATIENT, stored.id)

    assert [x.id for x in listed] == [stored.id]
    fields = {f.key: f for item in page.items for f in item.fields}
    assert fields["Q4.answer"].options == []
    assert fields["Q4_1.total_years"].blank_reason_text is None
    assert {item.applicability_text for item in page.items} == {None}


async def test_current_item_only_while_active() -> None:
    s = await Setup().open()
    stored = await s.put(current_item="Q3")
    ended = await s.put(status=SessionStatus.ENDED, current_item="Q3")

    assert (await s.service.page(PATIENT, ended.id)).current_item is None
    assert (await s.service.page(PATIENT, stored.id)).current_item == "Q3"


@pytest.mark.parametrize(
    ("status", "revisitable"),
    [
        (SessionStatus.ACTIVE, {"Q1.D01", "Q4"}),
        # The last item asked of an ended session is finished like the rest.
        (SessionStatus.ENDED, {"Q1.D01", "Q4", "Q3"}),
        (SessionStatus.ABORTED, set()),
        (SessionStatus.CLOSED, set()),
    ],
)
async def test_page_marks_exactly_the_revisitable_items(
    status: SessionStatus, revisitable: set[str]
) -> None:
    s = await Setup().open()
    # Q1.D01 and Q4 finished, Q4_1 finished but off now (Q4 says no); Q3 being asked,
    # or, once the session is no longer active, the last item asked and finished.
    finished = {"Q1.D01", "Q4", "Q4_1"}
    stored = await s.put(
        saved={"Q1.D01.diagnosed": False, "Q1.D01.on_medication": False, "Q4.answer": False},
        status=status,
        current_item="Q3",
        closed=frozenset(finished if status is SessionStatus.ACTIVE else finished | {"Q3"}),
    )

    page = await s.service.page(PATIENT, stored.id)

    assert {item.id for item in page.items if item.revisitable} == revisitable
    book = s.read.phrase_book
    assert {item.id: item.revisit_utterance for item in page.items if item.revisit_utterance} == {
        item_id: book.revisit_utterance(item_id) for item_id in revisitable
    }


@pytest.mark.parametrize(
    "newer",
    [{"version": "9.9.9"}, {"url": "https://example.test/fhir/Questionnaire/other"}],
    ids=["newer-version", "other-questionnaire"],
)
async def test_page_of_a_questionnaire_no_longer_active_offers_no_revisit(
    newer: dict[str, str],
) -> None:
    """An ended session stays on its version when another is activated (only active
    sessions move); it is view-only from then on (requirements §8)."""
    s = await Setup().open()
    stored = await s.put(
        saved={"Q1.D01.diagnosed": False, "Q1.D01.on_medication": False},
        status=SessionStatus.ENDED,
        current_item="Q3",
        closed=frozenset({"Q1.D01", "Q3"}),
    )
    before = await s.service.page(PATIENT, stored.id)

    await s.questionnaires.activate(questionnaire_content(**newer))
    page = await s.service.page(PATIENT, stored.id)

    assert [item.id for item in before.items if item.revisitable] == ["Q1.D01", "Q3"]
    assert [item.id for item in page.items if item.revisitable] == []
    assert {item.revisit_utterance for item in page.items} == {None}


async def test_two_blanks_without_split_send_no_blanks() -> None:
    s = await Setup().open()
    stored = await s.put(saved={"Q8_1.days": 3, "Q8_2.duration_minutes": 90})
    read = await s.questionnaires.version(s.version_id)
    s.questionnaires.version = AsyncMock(return_value=replace(read, page=None))  # type: ignore[method-assign]

    page = await s.service.page(PATIENT, stored.id)

    field = {f.key: f for item in page.items for f in item.fields}["Q8_2.duration_minutes"]
    assert field.value == 90
    assert field.blanks == []


@pytest.mark.parametrize("value", [10**30, 1e30])
async def test_huge_split_value_sends_no_blanks(value: SavedValue) -> None:
    s = await Setup().open()

    fields = await _fields(s, saved={"Q8_1.days": 3, "Q8_2.duration_minutes": value})

    assert fields["Q8_2.duration_minutes"].blanks == []


async def test_page_progress_counts_enabled_items_and_the_closed_among_them() -> None:
    s = await Setup().open()
    fresh = await s.put()
    midway = await s.put(saved={"Q4.answer": True}, closed=frozenset({"Q4", "Q3"}))

    first = (await s.service.page(PATIENT, fresh.id)).progress
    second = (await s.service.page(PATIENT, midway.id)).progress

    items = {i.id: i.applicability for i in (await s.service.page(PATIENT, fresh.id)).items}
    assert (first.done, first.total) == (0, sum(a == "enabled" for a in items.values()))
    assert first.total > 0
    assert (second.done, second.total) == (2, first.total + 1)  # Q4_1 turns on


@pytest.mark.parametrize("status", [SessionStatus.ENDED, SessionStatus.ABORTED])
async def test_page_progress_of_a_finished_session_counts_the_same_way(
    status: SessionStatus,
) -> None:
    s = await Setup().open()
    stored = await s.put(status=status, closed=frozenset({"Q3"}))

    page = await s.service.page(PATIENT, stored.id)

    assert page.progress.done == 1
    assert page.progress.total == sum(i.applicability == "enabled" for i in page.items)


async def test_page_progress_leaves_a_turned_off_item_out_of_both_counts() -> None:
    s = await Setup().open()
    stored = await s.put(saved={"Q6.answer": False}, closed=frozenset({"Q6", "Q6_1"}))

    page = await s.service.page(PATIENT, stored.id)

    by_id = {i.id: i.applicability for i in page.items}
    assert by_id["Q6_1"] == "not_applicable"
    assert page.progress.done == 1
    assert page.progress.total == sum(a == "enabled" for a in by_id.values())


class ShorterNewerReader:
    """Reads the national form; its version `SHORTER` keeps only the first `KEPT` items, so a
    count taken from that version differs from one taken from the form a session started on."""

    SHORTER = "9.9.9"
    KEPT = 2

    def __init__(self) -> None:
        self.inner = DataQuestionnaireReader()

    def read(self, content: QuestionnaireContent) -> ReadQuestionnaire:
        read = self.inner.read(content)
        questionnaire = read.questionnaire
        if questionnaire.version != self.SHORTER:
            return read
        kept = questionnaire.model_copy(update={"items": questionnaire.items[: self.KEPT]})
        return replace(read, questionnaire=kept)


async def test_page_progress_counts_on_the_sessions_own_version() -> None:
    """An ended session stays on its version when a newer one is activated: its page, and so
    its progress, comes from that version, not from the newer active one."""
    s = await Setup(ShorterNewerReader()).open()
    stored = await s.put(status=SessionStatus.ENDED, closed=frozenset({"Q3"}))
    before = (await s.service.page(PATIENT, stored.id)).progress

    await s.questionnaires.activate(questionnaire_content(version=ShorterNewerReader.SHORTER))
    assert len(s.questionnaires.active.read.questionnaire.items) == ShorterNewerReader.KEPT
    page = await s.service.page(PATIENT, stored.id)

    assert before.total > ShorterNewerReader.KEPT
    assert (page.progress.done, page.progress.total) == (before.done, before.total)
    assert page.progress.total == sum(i.applicability == "enabled" for i in page.items)
