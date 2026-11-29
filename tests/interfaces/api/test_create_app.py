"""The composition root: startup order, refusals and readiness over real parts.

The integration tests run the app's lifespan against a PostgreSQL container, two fake
OpenAI-compatible servers, the real questionnaire and the real system prompts.
"""

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import cast
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.adapters.questionnaire.loader import read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.application.errors import QuestionnaireVersionConflict
from openit.application.questionnaires import QuestionnaireService
from openit.domain.ports import UnitOfWorkFactory
from openit.domain.types import (
    FailureKind,
    PatientId,
    QuestionnaireContent,
    QuestionnaireVersion,
    SessionState,
    StoredModelError,
    StoredSession,
)
from openit.interfaces.api import app as app_module
from openit.interfaces.api.app import StartupRefused, _readiness, create_app, vllm_health_url
from openit.interfaces.settings import AppSettings
from tests.support.fake_openai import FakeOpenAIServer

ROOT = Path(__file__).resolve().parents[3]
QUESTIONNAIRE_DIR = ROOT / "questionnaires" / "national-health-screening"
PROMPTS_DIR = ROOT / "model-prompts" / "national-health-screening-1118"
LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)
# Nothing listens on port 1, so the identity provider is down in these tests.
UNREACHED_IDP = "http://127.0.0.1:1"


def test_vllm_health_url_strips_v1() -> None:
    assert vllm_health_url("http://h:8000/v1") == "http://h:8000/health"
    assert vllm_health_url("http://h:8000/v1/") == "http://h:8000/health"
    assert vllm_health_url("http://h:8000") == "http://h:8000/health"


def _settings(database_url: str, a: FakeOpenAIServer, b: FakeOpenAIServer) -> AppSettings:
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=database_url,
        questionnaire_dir=QUESTIONNAIRE_DIR,
        prompts_dir=PROMPTS_DIR,
        vllm_a_url=a.base_url,
        vllm_b_url=b.base_url,
        keycloak_public_url=UNREACHED_IDP,
        keycloak_internal_url=UNREACHED_IDP,
        web_client_secret=SecretStr("test-web-secret"),
        backend_client_secret=SecretStr("test-backend-secret"),
        public_base_url="http://test",
        session_secret=SecretStr("test-session-secret"),
    )


@asynccontextmanager
async def _database(database_url: str) -> AsyncIterator[UnitOfWorkFactory]:
    engine = create_async_engine(database_url)
    try:
        yield sql_uow_factory(engine)
    finally:
        await engine.dispose()


async def _register_inactive(factory: UnitOfWorkFactory) -> tuple[int, SessionState]:
    """The configured questionnaire stored but not active, as a previous start left it."""
    files = read_questionnaire_dir(QUESTIONNAIRE_DIR)
    content = QuestionnaireContent(
        questionnaire_json=files.questionnaire_json,
        phrases_yaml=files.phrases_yaml,
        phrase_tables_yaml=files.phrase_tables_yaml,
    )
    read = DataQuestionnaireReader().read(content)
    async with factory() as uow:
        version_id = await uow.questionnaires.add(
            QuestionnaireVersion(
                id=0,
                url=read.questionnaire.url,
                version=read.questionnaire.version,
                title=read.questionnaire.title,
                content_hash=read.content_hash,
                content=content,
                active=False,
                registered_at=LONG_AGO,
            )
        )
        await uow.commit()
    state = SessionState(
        questionnaire_url=read.questionnaire.url,
        questionnaire_version=read.questionnaire.version,
    )
    return version_id, state


async def _add_session(
    factory: UnitOfWorkFactory, version_id: int, state: SessionState
) -> StoredSession:
    session = StoredSession(
        id=uuid4(),
        owner_id=PatientId("p1"),
        questionnaire_version_id=version_id,
        state=state,
        turn_count=0,
        processing_token=None,
        processing_since=None,
        created_at=LONG_AGO,
        updated_at=LONG_AGO,
    )
    async with factory() as uow:
        await uow.sessions.add(session)
        await uow.commit()
    return session


def _client(app: FastAPI) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.integration
@pytest.mark.asyncio
async def test_startup_refuses_db_behind_head(postgres_url: str) -> None:
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        app = create_app(_settings(postgres_url, a, b))
        with pytest.raises(RuntimeError, match="openit-admin db upgrade"):
            async with app.router.lifespan_context(app):
                pass


@pytest.mark.integration
@pytest.mark.asyncio
async def test_startup_activates_questionnaire_and_clears_locks(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    async with _database(postgres_url) as factory:
        version_id, state = await _register_inactive(factory)
        session = await _add_session(factory, version_id, state)
        async with factory() as uow:
            # A lease left by a process that stopped mid-turn; still fresh, so only the
            # startup clearing can release it.
            now = datetime.now(UTC)
            assert await uow.sessions.try_lock(
                session.id, session.owner_id, uuid4(), now, now - timedelta(seconds=300)
            )
            await uow.commit()

        async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
            app = create_app(_settings(postgres_url, a, b))
            async with app.router.lifespan_context(app), factory() as uow:
                stored = await uow.sessions.get(session.id)
                active = await uow.questionnaires.active()

        assert stored is not None
        assert stored.processing_token is None
        assert stored.processing_since is None
        assert active is not None
        assert active.id == version_id


@pytest.mark.integration
@pytest.mark.asyncio
async def test_startup_purges_expired_model_errors(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    async with _database(postgres_url) as factory:
        version_id, state = await _register_inactive(factory)
        session = await _add_session(factory, version_id, state)
        async with factory() as uow:
            await uow.model_errors.add(
                StoredModelError(
                    session_id=session.id,
                    turn_seq=1,
                    kind=FailureKind.FORMAT_VIOLATION,
                    raw_output="{",
                    model_input={},
                    detail=None,
                    session_state=state.model_dump(mode="json"),
                    created_at=datetime.now(UTC) - timedelta(days=200),
                )
            )
            await uow.commit()

        async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
            app = create_app(_settings(postgres_url, a, b))
            async with app.router.lifespan_context(app):
                # The first purge runs in the background right after startup.
                for _ in range(100):
                    async with factory() as uow:
                        remaining = await uow.model_errors.list(session_id=session.id)
                    if not remaining:
                        break
                    await asyncio.sleep(0.05)

        assert remaining == []


@pytest.mark.integration
@pytest.mark.asyncio
async def test_readyz_reports_vllm_down(postgres_url: str) -> None:
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a:
        async with FakeOpenAIServer() as b:
            pass  # B is closed again: nothing listens on its port any more.
        app = create_app(_settings(postgres_url, a, b))
        async with app.router.lifespan_context(app), _client(app) as client:
            response = await client.get("/readyz")

    assert response.status_code == 503
    assert response.json()["checks"] == {
        "database": True,
        "vllm_a": True,
        "vllm_b": False,
        "keycloak": False,
    }


class _HangingEngine:
    """An engine whose connection never comes, like a database host that drops packets."""

    def connect(self) -> AbstractAsyncContextManager[None]:
        @asynccontextmanager
        async def hang() -> AsyncIterator[None]:
            await asyncio.Event().wait()
            yield

        return hang()


@pytest.mark.asyncio
async def test_readiness_database_check_that_hangs_counts_as_down() -> None:
    http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200)))
    readiness = _readiness(
        cast(AsyncEngine, _HangingEngine()), http, "http://a/v1", "http://b/v1", timeout=0.05
    )
    async with http, asyncio.timeout(5):
        checks = await readiness()
    assert checks == {"database": False, "vllm_a": True, "vllm_b": True}


def _offline_settings() -> AppSettings:
    """Settings whose database is never reached: the engine connects lazily."""
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url="postgresql+asyncpg://openit:SECRET-PW@127.0.0.1:1/openit",
        questionnaire_dir=QUESTIONNAIRE_DIR,
        prompts_dir=PROMPTS_DIR,
        vllm_a_url="http://127.0.0.1:1/v1",
        vllm_b_url="http://127.0.0.1:1/v1",
        keycloak_public_url=UNREACHED_IDP,
        keycloak_internal_url=UNREACHED_IDP,
        web_client_secret=SecretStr("test-web-secret"),
        backend_client_secret=SecretStr("test-backend-secret"),
        public_base_url="http://test",
        session_secret=SecretStr("test-session-secret"),
    )


async def _behind_head(database_url: str) -> bool:
    return False


async def _at_head(database_url: str) -> bool:
    return True


async def _conflict(*_args: object) -> object:
    raise QuestionnaireVersionConflict("https://example.test/Questionnaire/q", "9")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("is_at_head", "activate", "cause", "says"),
    [
        (_behind_head, None, None, "openit-admin db upgrade"),
        (_at_head, _conflict, QuestionnaireVersionConflict, "raise the version"),
    ],
)
async def test_startup_refusal_logs_the_operator_message(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    is_at_head: Callable[[str], Awaitable[bool]],
    activate: Callable[..., Awaitable[object]] | None,
    cause: type[Exception] | None,
    says: str,
) -> None:
    monkeypatch.setattr(app_module, "is_at_head", is_at_head)
    if activate is not None:
        monkeypatch.setattr(QuestionnaireService, "activate", activate)
    app = create_app(_offline_settings())

    with pytest.raises(StartupRefused) as refused:
        async with app.router.lifespan_context(app):
            pass

    message = str(refused.value)
    assert says in message
    assert cause is None or isinstance(refused.value.__cause__, cause)
    text = capsys.readouterr().err
    assert "SECRET-PW" not in text
    assert "example.test" not in text
    lines = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    assert {"level": "error", "event": message} in [
        {"level": line["level"], "event": line["event"]} for line in lines
    ]


def test_create_app_mounts_the_login_routes() -> None:
    app = create_app(_offline_settings())

    assert set(app.openapi()["paths"]) >= {
        "/auth/login",
        "/auth/callback",
        "/auth/logout",
        "/account/session",
        "/account/api-keys",
    }


@pytest.mark.asyncio
async def test_other_startup_failure_logs_its_class_only(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def unreachable(database_url: str) -> bool:
        raise ConnectionRefusedError(f"cannot reach {database_url}")

    monkeypatch.setattr(app_module, "is_at_head", unreachable)
    app = create_app(_offline_settings())

    with pytest.raises(ConnectionRefusedError):
        async with app.router.lifespan_context(app):
            pass

    text = capsys.readouterr().err
    assert "SECRET-PW" not in text
    assert "cannot reach" not in text
    lines = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    assert {
        "level": "error",
        "event": "startup failed",
        "error_kind": "startup:ConnectionRefusedError",
    } in [{key: line.get(key) for key in ("level", "event", "error_kind")} for line in lines]
