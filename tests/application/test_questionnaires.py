"""QuestionnaireService registers the configured version and applies version changes."""

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import pytest

from openit.adapters.questionnaire import read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.application.errors import NoActiveQuestionnaire, QuestionnaireVersionConflict
from openit.application.questionnaires import QuestionnaireService
from openit.domain.ports import QuestionnaireUnreadable, ReadQuestionnaire, UnitOfWorkFactory
from openit.domain.types import (
    PatientId,
    QuestionnaireContent,
    QuestionnaireVersion,
    SessionState,
    SessionStatus,
    StoredSession,
)
from tests.support.memory_uow import memory_uow_factory

pytestmark = pytest.mark.asyncio

DIRECTORY = Path(__file__).resolve().parents[2] / "questionnaires" / "national-health-screening"
NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)
OLD_URL = "https://openit.local/fhir/Questionnaire/national-health-screening"
OLD_VERSION = "1.3.0"


class FixedClock:
    def now(self) -> datetime:
        return NOW


class CountingReader:
    def __init__(self) -> None:
        self.inner = DataQuestionnaireReader()
        self.calls = 0

    def read(self, content: QuestionnaireContent) -> ReadQuestionnaire:
        self.calls += 1
        return self.inner.read(content)


def _content(
    url: str = OLD_URL, version: str = OLD_VERSION, extra: str = ""
) -> QuestionnaireContent:
    files = read_questionnaire_dir(DIRECTORY)

    def edit(text: str) -> str:
        # The phrase files carry the same url and version, so all three change together.
        return text.replace(OLD_URL, url).replace(f"version: {OLD_VERSION}", f"version: {version}")

    return QuestionnaireContent(
        questionnaire_json=edit(files.questionnaire_json).replace(
            f'"version": "{OLD_VERSION}"', f'"version": "{version}"'
        )
        + extra,
        phrases_yaml=edit(files.phrases_yaml),
        phrase_tables_yaml=edit(files.phrase_tables_yaml),
    )


def _service(
    factory: UnitOfWorkFactory, reader: CountingReader | None = None
) -> tuple[QuestionnaireService, CountingReader]:
    counting = reader or CountingReader()
    return QuestionnaireService(factory, counting, FixedClock()), counting


async def _add_session(
    factory: UnitOfWorkFactory,
    version_id: int,
    url: str = OLD_URL,
    version: str = OLD_VERSION,
    status: SessionStatus = SessionStatus.ACTIVE,
) -> StoredSession:
    session = StoredSession(
        id=uuid4(),
        owner_id=PatientId("patient"),
        questionnaire_version_id=version_id,
        state=SessionState(
            questionnaire_url=url,
            questionnaire_version=version,
            current_item="no-such-item",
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


async def _get(factory: UnitOfWorkFactory, session: StoredSession) -> StoredSession:
    async with factory() as uow:
        found = await uow.sessions.get(session.id)
    assert found is not None
    return found


async def test_first_activation_registers_and_activates() -> None:
    factory = memory_uow_factory()
    service, _ = _service(factory)

    active = await service.activate(_content())

    async with factory() as uow:
        row = await uow.questionnaires.active()
    assert row is not None
    assert row.id == active.version_id
    assert (row.url, row.version, row.active, row.registered_at) == (
        OLD_URL,
        OLD_VERSION,
        True,
        NOW,
    )
    assert row.title == active.read.questionnaire.title
    assert row.content_hash == active.read.content_hash
    assert service.active == active


async def test_active_before_activate_raises() -> None:
    service, _ = _service(memory_uow_factory())

    with pytest.raises(NoActiveQuestionnaire):
        _ = service.active


async def test_unreadable_content_propagates() -> None:
    service, _ = _service(memory_uow_factory())
    broken = _content().model_copy(update={"phrases_yaml": "questionnaire: ["})

    with pytest.raises(QuestionnaireUnreadable):
        await service.activate(broken)


async def test_same_version_same_hash_reactivates_old_version() -> None:
    factory = memory_uow_factory()
    service, _ = _service(factory)
    first = await service.activate(_content())
    second_version = await service.activate(_content(version="2.0.0"))

    again = await service.activate(_content())

    assert again.version_id == first.version_id
    assert second_version.version_id != first.version_id
    async with factory() as uow:
        active = await uow.questionnaires.active()
    assert active is not None
    assert active.id == first.version_id


async def test_same_version_different_hash_is_conflict() -> None:
    factory = memory_uow_factory()
    service, _ = _service(factory)
    first = await service.activate(_content())

    with pytest.raises(QuestionnaireVersionConflict) as caught:
        await service.activate(_content(extra="\n"))

    assert (caught.value.url, caught.value.version) == (OLD_URL, OLD_VERSION)
    assert "raise the version in all three questionnaire files" in str(caught.value)
    assert service.active == first
    async with factory() as uow:
        active = await uow.questionnaires.active()
    assert active is not None
    assert active.id == first.version_id


async def test_new_version_same_url_migrates_active_sessions() -> None:
    factory = memory_uow_factory()
    service, _ = _service(factory)
    first = await service.activate(_content())
    session = await _add_session(factory, first.version_id)
    ended = await _add_session(factory, first.version_id, status=SessionStatus.ENDED)

    second = await service.activate(_content(version="2.0.0"))

    moved = await _get(factory, session)
    assert moved.questionnaire_version_id == second.version_id
    assert moved.state.questionnaire_version == "2.0.0"
    assert moved.state.questionnaire_url == OLD_URL
    assert moved.state.current_item != "no-such-item"
    assert moved.turn_count == 3
    assert moved.updated_at == NOW
    assert (await _get(factory, ended)).questionnaire_version_id == first.version_id


async def test_different_url_closes_active_sessions_only() -> None:
    factory = memory_uow_factory()
    service, _ = _service(factory)
    first = await service.activate(_content())
    active_session = await _add_session(factory, first.version_id)
    ended = await _add_session(factory, first.version_id, status=SessionStatus.ENDED)

    other = await service.activate(_content(url="https://openit.local/fhir/Questionnaire/other"))

    closed = await _get(factory, active_session)
    assert closed.state.status is SessionStatus.CLOSED
    assert closed.questionnaire_version_id == first.version_id
    assert closed.state.questionnaire_url == OLD_URL
    assert closed.updated_at == NOW
    untouched = await _get(factory, ended)
    assert untouched.state.status is SessionStatus.ENDED
    assert untouched.questionnaire_version_id == first.version_id
    assert other.version_id != first.version_id


async def test_closed_session_page_renders_from_stored_copy() -> None:
    factory = memory_uow_factory()
    service, _ = _service(factory)
    first = await service.activate(_content())
    await service.activate(_content(url="https://openit.local/fhir/Questionnaire/other"))

    old = await service.version(first.version_id)

    assert old.questionnaire.url == OLD_URL
    assert old.content_hash == first.read.content_hash


async def test_stored_version_read_once() -> None:
    factory = memory_uow_factory()
    first_service, _ = _service(factory)
    first = await first_service.activate(_content())
    await first_service.activate(_content(version="2.0.0"))
    service, reader = _service(factory)

    one = await service.version(first.version_id)
    two = await service.version(first.version_id)

    assert one is two
    assert reader.calls == 1


async def test_active_version_is_seeded_into_the_cache() -> None:
    service, reader = _service(memory_uow_factory())
    active = await service.activate(_content())

    assert await service.version(active.version_id) is active.read
    assert reader.calls == 1


async def test_unknown_version_is_key_error() -> None:
    service, _ = _service(memory_uow_factory())

    with pytest.raises(KeyError):
        await service.version(999)


async def test_activate_requires_page() -> None:
    service, _ = _service(memory_uow_factory())
    content = _content()
    start = content.phrases_yaml.index("\npage:")
    end = content.phrases_yaml.index("\nfields:")
    without_page = content.model_copy(
        update={"phrases_yaml": content.phrases_yaml[:start] + content.phrases_yaml[end:]}
    )

    with pytest.raises(QuestionnaireUnreadable, match="the page section is required"):
        await service.activate(without_page)


async def test_stored_version_without_page_still_reads() -> None:
    factory = memory_uow_factory()
    content = _content()
    start = content.phrases_yaml.index("\npage:")
    end = content.phrases_yaml.index("\nfields:")
    old = content.model_copy(
        update={"phrases_yaml": content.phrases_yaml[:start] + content.phrases_yaml[end:]}
    )
    first, _ = _service(factory)
    async with factory() as uow:
        version_id = await uow.questionnaires.add(
            QuestionnaireVersion(
                id=0,
                url=OLD_URL,
                version=OLD_VERSION,
                title="t",
                content_hash="h",
                content=old,
                active=False,
                registered_at=NOW,
            )
        )
        await uow.commit()

    read = await first.version(version_id)

    assert read.page is None
