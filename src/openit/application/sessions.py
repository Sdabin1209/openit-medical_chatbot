"""Session use cases: start, list, summarise, draw the questionnaire page, delete.

Every read checks the owner; a foreign session looks the same as a missing one.
The page iterates the session's own questionnaire version, so saved values for
fields the version no longer has never show (requirements §8). Display text
comes only from the phrase book.
"""

import builtins
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from openit.application.errors import SessionBusy, SessionNotFound
from openit.application.questionnaires import QuestionnaireService
from openit.domain.enablement import enablement
from openit.domain.ports import Clock, ReadQuestionnaire, UnitOfWorkFactory
from openit.domain.progress import progress_counts
from openit.domain.revisit import revisitable_items
from openit.domain.types import (
    BLANK_MARK,
    Enablement,
    Field,
    PageWords,
    PatientId,
    SavedValue,
    Section,
    SessionState,
    SessionStatus,
    StoredSession,
    ValueKind,
    number_text,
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


class OptionView(_Frozen):
    code: str
    display: str
    selected: bool


class GroupView(_Frozen):
    id: str
    label: str


class FieldView(_Frozen):
    key: str
    value: SavedValue | None
    display: str | None
    blank_reason: str | None
    label: str
    kind: ValueKind
    options: builtins.list[OptionView]
    blanks: builtins.list[str]
    group: GroupView | None
    blank_reason_text: str | None


class ItemView(_Frozen):
    id: str
    text: str
    applicability: Literal["enabled", "not_applicable", "parent_unanswered"]
    fields: builtins.list[FieldView]
    prefix: str
    applicability_text: str | None
    # The patient may answer this finished item again (Q97): the same check the revisit
    # request gets. The words such a revisit puts in the patient's mouth, from the
    # questionnaire data, while it is revisitable; the chat shows them as the patient's.
    revisitable: bool
    revisit_utterance: str | None


class NoteEntryView(_Frozen):
    type: Literal["note"]
    text: str


class ItemEntryView(_Frozen):
    type: Literal["item"]
    item_id: str


class SectionView(_Frozen):
    id: str
    title: str
    entries: builtins.list[NoteEntryView | ItemEntryView]


class Progress(_Frozen):
    """Finished items out of the items that apply now."""

    done: int
    total: int


class QuestionnairePage(_Frozen):
    """The page carries no counselor words (Q15)."""

    session_id: UUID
    status: SessionStatus
    items: builtins.list[ItemView]
    title: str
    current_item: str | None
    sections: builtins.list[SectionView]
    progress: Progress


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


def _applicability_text(applicability: str, page: PageWords | None) -> str | None:
    if page is None:
        return None
    if applicability == "not_applicable":
        return page.not_applicable
    if applicability == "parent_unanswered":
        return page.parent_unanswered
    return None


def _section_view(section: Section) -> SectionView:
    entries: list[NoteEntryView | ItemEntryView] = []
    for entry in section.entries:
        if entry.note is not None:
            entries.append(NoteEntryView(type="note", text=entry.note))
        elif entry.item_id is not None:
            entries.append(ItemEntryView(type="item", item_id=entry.item_id))
    return SectionView(id=section.id, title=section.title, entries=entries)


def _options(field: Field, value: SavedValue | None, page: PageWords | None) -> list[OptionView]:
    if field.kind is ValueKind.BOOLEAN:
        if page is None:
            return []
        return [
            OptionView(code="true", display=page.boolean_true, selected=value is True),
            OptionView(code="false", display=page.boolean_false, selected=value is False),
        ]
    return [
        OptionView(code=c.code, display=c.display, selected=value == c.code) for c in field.choices
    ]


def _whole(number: Decimal) -> str:
    return str(int(number)) if number == number.to_integral_value() else str(number)


def _blanks(field: Field, value: SavedValue | None, split: tuple[int, ...] | None) -> list[str]:
    if field.kind not in (ValueKind.INTEGER, ValueKind.DECIMAL):
        return []
    count = len(split) if split else max(field.text.count(BLANK_MARK), 1)
    if value is None or isinstance(value, (bool, str)):
        return [""] * count
    if not split:
        # Several blanks and no unit split (a version without page): the form cannot
        # tell which blank takes the value, so it shows `display` instead.
        return [number_text(value)] if count == 1 else []
    try:
        rest = Decimal(str(value))
        blanks = []
        for factor in split[:-1]:
            part, rest = divmod(rest, factor)
            blanks.append(_whole(part))
        return [*blanks, _whole(rest)]
    except InvalidOperation:
        return []


def _field_view(
    field: Field, read: ReadQuestionnaire, state: SessionState, *, applicable: bool
) -> FieldView | None:
    page = read.page
    value = state.saved.get(field.key) if applicable else None
    reason = state.blank_reasons.get(field.key) if applicable else None
    if page is not None and field.key in page.hidden_when_empty and value is None and not reason:
        return None
    return FieldView(
        key=field.key,
        value=value,
        display=None if value is None else read.phrase_book.display(field.key, value),
        blank_reason=reason,
        label=field.text,
        kind=field.kind,
        options=_options(field, value, page) if applicable else _options(field, None, page),
        blanks=_blanks(field, value, page.split.get(field.key) if page else None)
        if applicable
        else [],
        group=(
            GroupView(id=field.group_id, label=field.group_text)
            if field.group_id is not None and field.group_text is not None
            else None
        ),
        blank_reason_text=None
        if page is None or reason is None
        else page.blank_reasons.get(reason),
    )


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
        questionnaire, state = read.questionnaire, session.state
        # Judged on the active questionnaire, as the revisit request is: a session of
        # another version or questionnaire offers none.
        active = self._questionnaires.active.read
        revisitable = revisitable_items(state, active.questionnaire)
        items = []
        for item in questionnaire.items:
            applicability = _APPLICABILITY[enablement(item, questionnaire, state.saved)]
            fields = [
                _field_view(field, read, state, applicable=applicability == "enabled")
                for field in item.fields
            ]
            items.append(
                ItemView(
                    id=item.id,
                    text=item.text,
                    applicability=applicability,
                    fields=[view for view in fields if view is not None],
                    prefix=item.prefix,
                    applicability_text=_applicability_text(applicability, read.page),
                    revisitable=item.id in revisitable,
                    revisit_utterance=active.phrase_book.revisit_utterance(item.id)
                    if item.id in revisitable
                    else None,
                )
            )
        done, total = progress_counts(state, questionnaire)
        return QuestionnairePage(
            session_id=session.id,
            status=state.status,
            items=items,
            title=questionnaire.title,
            current_item=state.current_item if state.status is SessionStatus.ACTIVE else None,
            sections=[_section_view(section) for section in questionnaire.sections],
            progress=Progress(done=done, total=total),
        )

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
