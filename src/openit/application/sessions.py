"""Session use cases: start, list, summarise, draw the questionnaire page, delete.

Every read checks the owner; a foreign session looks the same as a missing one.
The page iterates the session's own questionnaire version, so saved values for
fields the version no longer has never show (requirements §8). Display text
comes only from the phrase book.
"""

import builtins
from datetime import datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from openit.application.errors import SessionBusy, SessionNotFound
from openit.application.questionnaires import QuestionnaireService
from openit.domain.enablement import enablement
from openit.domain.ports import Clock, UnitOfWorkFactory
from openit.domain.types import (
    Enablement,
    PatientId,
    SavedValue,
    SessionState,
    SessionStatus,
    StoredSession,
)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


class SessionSummary(_Frozen):
    id: UUID
    status: SessionStatus
    questionnaire_title: str
    questionnaire_version: str
    last_reply: str | None
    created_at: datetime
    updated_at: datetime


class FieldView(_Frozen):
    key: str
    value: SavedValue | None
    display: str | None
    blank_reason: str | None


class ItemView(_Frozen):
    id: str
    text: str
    applicability: Literal["enabled", "not_applicable", "parent_unanswered"]
    fields: builtins.list[FieldView]


class QuestionnairePage(_Frozen):
    """The page carries no counselor words (Q15)."""

    session_id: UUID
    status: SessionStatus
    items: builtins.list[ItemView]


class Message(_Frozen):
    seq: int
    utterance: str | None
    reply: str
    created_at: datetime


_APPLICABILITY: dict[Enablement, Literal["enabled", "not_applicable", "parent_unanswered"]] = {
    Enablement.ENABLED: "enabled",
    Enablement.NOT_APPLICABLE: "not_applicable",
    Enablement.PARENT_UNANSWERED: "parent_unanswered",
}


class SessionService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        questionnaires: QuestionnaireService,
        clock: Clock,
        stale_lock_seconds: float = 300.0,
    ) -> None:
        self._uow_factory = uow_factory
        self._questionnaires = questionnaires
        self._clock = clock
        self._stale_lock_seconds = stale_lock_seconds

    async def start(self, patient: PatientId) -> SessionSummary:
        active = self._questionnaires.active
        questionnaire = active.read.questionnaire
        now = self._clock.now()
        session = StoredSession(
            id=uuid4(),
            owner_id=patient,
            questionnaire_version_id=active.version_id,
            state=SessionState(
                questionnaire_url=questionnaire.url,
                questionnaire_version=questionnaire.version,
            ),
            turn_count=0,
            processing_token=None,
            processing_since=None,
            created_at=now,
            updated_at=now,
        )
        async with self._uow_factory() as uow:
            await uow.sessions.add(session)
            await uow.commit()
        return await self._summarize(session)

    async def list(self, patient: PatientId) -> builtins.list[SessionSummary]:
        async with self._uow_factory() as uow:
            sessions = await uow.sessions.list_for(patient)
        return [await self._summarize(session) for session in sessions]

    async def summary(self, patient: PatientId, session_id: UUID) -> SessionSummary:
        return await self._summarize(await self._owned(patient, session_id))

    async def page(self, patient: PatientId, session_id: UUID) -> QuestionnairePage:
        session = await self._owned(patient, session_id)
        read = await self._questionnaires.version(session.questionnaire_version_id)
        questionnaire, book, state = read.questionnaire, read.phrase_book, session.state
        items = [
            ItemView(
                id=item.id,
                text=item.text,
                applicability=_APPLICABILITY[enablement(item, questionnaire, state.saved)],
                fields=[
                    FieldView(
                        key=field.key,
                        value=value,
                        display=None if value is None else book.display(field.key, value),
                        blank_reason=state.blank_reasons.get(field.key),
                    )
                    for field in item.fields
                    for value in (state.saved.get(field.key),)
                ],
            )
            for item in questionnaire.items
        ]
        return QuestionnairePage(session_id=session.id, status=state.status, items=items)

    async def messages(self, patient: PatientId, session_id: UUID) -> builtins.list[Message]:
        await self._owned(patient, session_id)
        async with self._uow_factory() as uow:
            turns = await uow.turns.list_for(session_id)
        return [
            Message(seq=t.seq, utterance=t.utterance, reply=t.reply, created_at=t.created_at)
            for t in turns
        ]

    async def delete(self, patient: PatientId, session_id: UUID) -> None:
        stale_before = self._clock.now() - timedelta(seconds=self._stale_lock_seconds)
        async with self._uow_factory() as uow:
            session = await uow.sessions.get(session_id)
            if session is None or session.owner_id != patient:
                raise SessionNotFound
            if not await uow.sessions.delete(session_id, stale_before):
                raise SessionBusy
            await uow.commit()

    async def _owned(self, patient: PatientId, session_id: UUID) -> StoredSession:
        async with self._uow_factory() as uow:
            session = await uow.sessions.get(session_id)
        if session is None or session.owner_id != patient:
            raise SessionNotFound
        return session

    async def _summarize(self, session: StoredSession) -> SessionSummary:
        read = await self._questionnaires.version(session.questionnaire_version_id)
        return SessionSummary(
            id=session.id,
            status=session.state.status,
            questionnaire_title=read.questionnaire.title,
            questionnaire_version=read.questionnaire.version,
            last_reply=session.state.last_reply,
            created_at=session.created_at,
            updated_at=session.updated_at,
        )
