"""Register the configured questionnaire version and apply the operator's change.

A new version of the same questionnaire moves active sessions onto it; a different
questionnaire closes them (design §9, §15 item 4). All of it is one unit of work.
"""

from dataclasses import dataclass

from openit.application.errors import NoActiveQuestionnaire, QuestionnaireVersionConflict
from openit.domain.migration import migrate_state
from openit.domain.ports import (
    Clock,
    QuestionnaireReader,
    QuestionnaireUnreadable,
    ReadQuestionnaire,
    UnitOfWorkFactory,
)
from openit.domain.types import QuestionnaireContent, QuestionnaireVersion, SessionStatus


@dataclass(frozen=True)
class ActiveQuestionnaire:
    version_id: int
    read: ReadQuestionnaire


class QuestionnaireService:
    def __init__(
        self, uow_factory: UnitOfWorkFactory, reader: QuestionnaireReader, clock: Clock
    ) -> None:
        self._uow_factory = uow_factory
        self._reader = reader
        self._clock = clock
        self._active: ActiveQuestionnaire | None = None
        self._cache: dict[int, ReadQuestionnaire] = {}

    @property
    def active(self) -> ActiveQuestionnaire:
        if self._active is None:
            raise NoActiveQuestionnaire
        return self._active

    async def activate(self, content: QuestionnaireContent) -> ActiveQuestionnaire:
        read = self._reader.read(content)
        if read.page is None:
            raise QuestionnaireUnreadable(
                "the page section is required to activate a questionnaire"
            )
        url = read.questionnaire.url
        version = read.questionnaire.version
        now = self._clock.now()
        async with self._uow_factory() as uow:
            row = await uow.questionnaires.get_by(url, version)
            if row is not None and row.content_hash != read.content_hash:
                raise QuestionnaireVersionConflict(url, version)
            if row is None:
                new_id = await uow.questionnaires.add(
                    QuestionnaireVersion(
                        id=0,
                        url=url,
                        version=version,
                        title=read.questionnaire.title,
                        content_hash=read.content_hash,
                        content=content,
                        active=False,
                        registered_at=now,
                    )
                )
            else:
                new_id = row.id
            previous = await uow.questionnaires.active()
            await uow.questionnaires.set_active(new_id)
            if previous is not None and previous.id != new_id:
                closing = read.phrase_book.closing()
                for session in await uow.sessions.list_active():
                    if session.questionnaire_version_id == new_id:
                        continue
                    state = session.state
                    if state.questionnaire_url == url:
                        await uow.sessions.replace_state(
                            session.id,
                            migrate_state(state, read.questionnaire, closing),
                            new_id,
                            now,
                        )
                    else:
                        await uow.sessions.replace_state(
                            session.id,
                            state.model_copy(update={"status": SessionStatus.CLOSED}),
                            session.questionnaire_version_id,
                            now,
                        )
            await uow.commit()
        active = ActiveQuestionnaire(new_id, read)
        self._cache[new_id] = read
        self._active = active
        return active

    async def version(self, version_id: int) -> ReadQuestionnaire:
        cached = self._cache.get(version_id)
        if cached is not None:
            return cached
        async with self._uow_factory() as uow:
            row = await uow.questionnaires.get(version_id)
        if row is None:
            raise KeyError(version_id)
        read = self._reader.read(row.content)
        self._cache[version_id] = read
        return read
