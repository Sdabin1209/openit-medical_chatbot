"""The composition root: startup order, refusals and readiness over real parts.

The integration tests run the app's lifespan against a PostgreSQL container, two fake
OpenAI-compatible servers, the real questionnaire and the real system prompts.
"""

import asyncio
import json
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
import openai
import pytest
from fastapi import FastAPI
from openai import AsyncOpenAI
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from openit.adapters.db.migrate import upgrade_to_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.adapters.keycloak.provider import KeycloakIdentityProvider
from openit.adapters.llm.client_policy import apply_client_policy
from openit.adapters.llm.counselor import VllmCounselor
from openit.adapters.llm.interpreter import VllmInterpreter
from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.loader import load_questionnaire, read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService
from openit.application.errors import QuestionnaireVersionConflict, RateLimited
from openit.application.model_errors import ModelErrorService
from openit.application.questionnaires import QuestionnaireService
from openit.application.suggestions import Suggestions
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
from openit.interfaces.api.app import StartupRefused, _readiness, create_app, vllm_models_url
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.settings import AppSettings
from tests.support.fake_openai import FakeOpenAIServer, FakeReply
from tests.support.memory_uow import memory_uow_factory

ROOT = Path(__file__).resolve().parents[3]
QUESTIONNAIRE_DIR = ROOT / "questionnaires" / "national-health-screening"
PROMPTS_DIR = ROOT / "model-prompts" / "national-health-screening-1118"
LONG_AGO = datetime(2026, 1, 1, tzinfo=UTC)
# Nothing listens on port 1, so the identity provider is down in these tests.
UNREACHED_IDP = "http://127.0.0.1:1"


def test_vllm_models_url_ends_in_v1_models() -> None:
    assert vllm_models_url("http://h:8000/v1") == "http://h:8000/v1/models"
    assert vllm_models_url("http://h:8000/v1/") == "http://h:8000/v1/models"
    assert vllm_models_url("http://h:8000") == "http://h:8000/v1/models"


def _settings(database_url: str, a: FakeOpenAIServer, b: FakeOpenAIServer) -> AppSettings:
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=SecretStr(database_url),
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
        address_limits="on",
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
        cast(AsyncEngine, _HangingEngine()), http, "http://a/v1", "http://b/v1", None, timeout=0.05
    )
    async with http, asyncio.timeout(5):
        checks = await readiness()
    assert checks == {"database": False, "vllm_a": True, "vllm_b": True}


class _OkEngine:
    def connect(self) -> AbstractAsyncContextManager[Any]:
        @asynccontextmanager
        async def ok() -> AsyncIterator[Any]:
            class Connection:
                async def execute(self, *_: Any) -> None:
                    return None

            yield Connection()

        return ok()


@pytest.mark.asyncio
async def test_readiness_asks_each_model_server_with_the_key() -> None:
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((str(request.url), request.headers.get("authorization")))
        good = request.headers.get("authorization") == "Bearer model-key"
        # vLLM's /health says 200 with a wrong key; /v1/models says 401.
        return httpx.Response(200 if good or request.url.host == "open" else 401)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    readiness = _readiness(
        cast(AsyncEngine, _OkEngine()),
        http,
        "http://a:1/v1",
        "http://open/v1",
        SecretStr("model-key"),
    )
    async with http:
        checks = await readiness()
    assert checks == {"database": True, "vllm_a": True, "vllm_b": True}
    assert sorted(seen) == [
        ("http://a:1/v1/models", "Bearer model-key"),
        ("http://open/v1/models", "Bearer model-key"),
    ]


@pytest.mark.asyncio
async def test_readiness_counts_a_model_server_that_refuses_the_key_as_down() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    readiness = _readiness(
        cast(AsyncEngine, _OkEngine()), http, "http://a/v1", "http://b/v1", SecretStr("wrong")
    )
    async with http:
        checks = await readiness()
    assert checks == {"database": True, "vllm_a": False, "vllm_b": False}


@pytest.mark.asyncio
async def test_readiness_sends_no_header_without_a_key() -> None:
    headers: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        headers.append(request.headers.get("authorization"))
        return httpx.Response(200)

    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    readiness = _readiness(cast(AsyncEngine, _OkEngine()), http, "http://a/v1", "http://b/v1", None)
    async with http:
        await readiness()
    assert headers == [None, None]


def offline_settings() -> AppSettings:
    """Settings whose database is never reached: the engine connects lazily."""
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=SecretStr("postgresql+asyncpg://openit:SECRET-PW@127.0.0.1:1/openit"),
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
        address_limits="on",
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
    app = create_app(offline_settings())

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
    app = create_app(offline_settings())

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
    app = create_app(offline_settings())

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


def _start_without_database(monkeypatch: pytest.MonkeyPatch) -> UnitOfWorkFactory:
    """Let the lifespan finish over the in-memory unit of work, which is returned: no
    database is reached."""
    factory = memory_uow_factory()
    monkeypatch.setattr(app_module, "is_at_head", _at_head)
    monkeypatch.setattr(app_module, "sql_uow_factory", lambda _engine: factory)
    return factory


@pytest.mark.asyncio
async def test_create_app_wires_the_services_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    provider_args: list[tuple[str, ...]] = []
    auth_options: list[dict[str, Any]] = []
    closed: list[bool] = []

    class Provider(KeycloakIdentityProvider):
        def __init__(self, *args: str) -> None:
            provider_args.append(args)
            super().__init__(*args)

        async def close(self) -> None:
            closed.append(True)
            await super().close()

    class Auth(AuthService):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            auth_options.append(kwargs)
            super().__init__(*args, **kwargs)

    _start_without_database(monkeypatch)
    monkeypatch.setattr(app_module, "KeycloakIdentityProvider", Provider)
    monkeypatch.setattr(app_module, "AuthService", Auth)
    settings = offline_settings().model_copy(
        update={
            "keycloak_public_url": "https://auth.example.test",
            "keycloak_realm": "realm-2",
            "web_client_id": "web-2",
            "backend_client_id": "backend-2",
            "patient_role": "member",
            "session_idle_minutes": 7,
            "session_max_hours": 3,
            "api_key_issue_max_session_minutes": 4,
        }
    )
    app = create_app(settings)

    async with app.router.lifespan_context(app), _client(app) as client:
        limits = app.state.services.rate_limits
        for _ in range(30):
            limits.check("turn", "p1")
        with pytest.raises(RateLimited):
            limits.check("turn", "p1")
        login = await client.get("/auth/login")
        assert closed == []

    assert closed == [True]
    assert app.state.services.api_key_issue_max_session == timedelta(minutes=4)
    # From the public address and the realm, not the internal address.
    assert app.state.account_console_url == "https://auth.example.test/realms/realm-2/account"
    assert provider_args == [
        (UNREACHED_IDP, "realm-2", "web-2", "test-web-secret", "backend-2", "test-backend-secret")
    ]
    assert auth_options == [
        {"patient_role": "member", "idle": timedelta(minutes=7), "max_age": timedelta(hours=3)}
    ]
    # The browser goes to the public address; the redirect URI is under the app's own.
    location = urlsplit(login.headers["location"])
    assert login.status_code == 302
    assert location.netloc == "auth.example.test"
    assert location.path == "/realms/realm-2/protocol/openid-connect/auth"
    query = parse_qs(location.query)
    assert query["client_id"] == ["web-2"]
    assert query["redirect_uri"] == ["http://test/auth/callback"]


@pytest.mark.parametrize(("expose", "url"), [(False, None), (True, "/openapi.json")])
def test_create_app_takes_expose_api_docs_from_settings(expose: bool, url: str | None) -> None:
    app = create_app(offline_settings().model_copy(update={"expose_api_docs": expose}))

    assert app.openapi_url == url
    assert (app.docs_url, app.redoc_url) == (("/docs", "/redoc") if expose else (None, None))


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [302, 307])
async def test_vllm_clients_follow_no_redirect(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """ASVS 15.3.2: neither model client the app builds goes where a redirect points."""
    clients: list[AsyncOpenAI] = []

    def recording(adapter: Callable[..., Any]) -> Callable[..., Any]:
        def build(client: AsyncOpenAI, *args: Any, **kwargs: Any) -> Any:
            clients.append(client)
            return adapter(client, *args, **kwargs)

        return build

    _start_without_database(monkeypatch)
    monkeypatch.setattr(app_module, "VllmInterpreter", recording(VllmInterpreter))
    monkeypatch.setattr(app_module, "VllmCounselor", recording(VllmCounselor))
    async with FakeOpenAIServer() as server:
        app = create_app(
            _settings(offline_settings().database_url.get_secret_value(), server, server)
        )
        async with app.router.lifespan_context(app):
            assert len(clients) == 2
            for client in clients:
                server.queue(FakeReply(chunks=[], status=status, location=server.redirect_url))
                with pytest.raises(openai.APIStatusError) as refused:
                    await apply_client_policy(client).chat.completions.create(
                        model="m", messages=[{"role": "user", "content": "hi"}]
                    )
                assert refused.value.status_code == status

    assert len(server.requests) == 2
    assert server.redirected == []


_MAINTENANCE = ("model errors", "sessions", "api keys", "rate limits")


@pytest.mark.asyncio
@pytest.mark.parametrize("failing", _MAINTENANCE)
async def test_daily_maintenance_runs_every_job_though_one_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], failing: str
) -> None:
    ran: list[str] = []

    def record(job: str) -> int:
        ran.append(job)
        if job == failing:
            raise RuntimeError("text-that-must-not-be-logged")
        return 0

    def awaited(job: str) -> Callable[[object], Awaitable[int]]:
        async def run(_service: object) -> int:
            return record(job)

        return run

    _start_without_database(monkeypatch)
    monkeypatch.setattr(app_module, "_MAINTENANCE_INTERVAL_SECONDS", 0.01)
    monkeypatch.setattr(ModelErrorService, "purge", awaited("model errors"))
    monkeypatch.setattr(AuthService, "purge_sessions", awaited("sessions"))
    monkeypatch.setattr(ApiKeyService, "cleanup", awaited("api keys"))
    monkeypatch.setattr(RateLimits, "purge", lambda _limits: record("rate limits"))
    app = create_app(offline_settings())

    async with app.router.lifespan_context(app), asyncio.timeout(5):
        # Two rounds: the failure ends neither the round nor the loop.
        while len(ran) < 2 * len(_MAINTENANCE):
            await asyncio.sleep(0.01)

    assert ran[: 2 * len(_MAINTENANCE)] == list(_MAINTENANCE) * 2
    text = capsys.readouterr().err
    assert "text-that-must-not-be-logged" not in text
    lines = [json.loads(line) for line in text.splitlines() if line.startswith("{")]
    # The startup line about the address limits is no failure.
    failures = {
        (line["level"], line.get("error_kind"))
        for line in lines
        if not line["event"].startswith("address_limits_")
    }
    assert failures == {("warning", "internal:RuntimeError")}


def test_app_knows_the_account_console_url() -> None:
    app = create_app(offline_settings())

    assert app.state.account_console_url == f"{UNREACHED_IDP.rstrip('/')}/realms/openit/account"


@pytest.mark.parametrize(("choice", "counts"), [("on", True), ("off", False)])
@pytest.mark.asyncio
async def test_address_limits_follow_the_setting_and_startup_logs_it(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    choice: Literal["on", "off"],
    counts: bool,
) -> None:
    _start_without_database(monkeypatch)
    app = create_app(offline_settings().model_copy(update={"address_limits": choice}))

    async with app.router.lifespan_context(app):
        limits = app.state.services.rate_limits
        refused = False
        try:
            for _ in range(100):
                limits.check("auth", "k")
                limits.check("bearer", "k")
        except RateLimited:
            refused = True
        for _ in range(30):
            limits.check("turn", "p")
        with pytest.raises(RateLimited):
            limits.check("turn", "p")

    assert refused is counts
    lines = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    events = {line["event"] for line in lines}
    assert f"address_limits_{choice}" in events
    assert f"address_limits_{'off' if choice == 'on' else 'on'}" not in events


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "expected"), [(None, "EMPTY"), ("model-key-value", "model-key-value")]
)
async def test_vllm_clients_carry_the_model_key(
    monkeypatch: pytest.MonkeyPatch, key: str | None, expected: str
) -> None:
    clients: list[AsyncOpenAI] = []

    def recording(adapter: Callable[..., Any]) -> Callable[..., Any]:
        def build(client: AsyncOpenAI, *args: Any, **kwargs: Any) -> Any:
            clients.append(client)
            return adapter(client, *args, **kwargs)

        return build

    _start_without_database(monkeypatch)
    monkeypatch.setattr(app_module, "VllmInterpreter", recording(VllmInterpreter))
    monkeypatch.setattr(app_module, "VllmCounselor", recording(VllmCounselor))
    settings = offline_settings().model_copy(
        update={"vllm_api_key": None if key is None else SecretStr(key)}
    )
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        assert [client.api_key for client in clients] == [expected, expected]


@pytest.mark.asyncio
async def test_app_readiness_sends_the_model_key_from_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fails if `create_app` builds readiness without `settings.vllm_api_key`: the model
    servers answer 401 to a probe without the key, which would count them as down."""
    _start_without_database(monkeypatch)
    async with (
        FakeOpenAIServer(api_key="model-key") as a,
        FakeOpenAIServer(api_key="model-key") as b,
    ):
        settings = offline_settings().model_copy(
            update={
                "vllm_a_url": a.base_url,
                "vllm_b_url": b.base_url,
                "vllm_api_key": SecretStr("model-key"),
            }
        )
        app = create_app(settings)
        async with app.router.lifespan_context(app):
            checks = await app.state.services.readiness()

    assert checks["vllm_a"] is True
    assert checks["vllm_b"] is True


_ASKED_ITEM = "Q1.D01"


def _questionnaire_folder(tmp_path: Path, suggestions: str | None) -> Path:
    """The real questionnaire's three files, with the given suggestions file or none."""
    folder = tmp_path / "questionnaire"
    folder.mkdir()
    for name in ("questionnaire.json", "phrases.yaml", "phrase-tables.yaml"):
        shutil.copy(QUESTIONNAIRE_DIR / name, folder / name)
    if suggestions is not None:
        (folder / "suggestions.yaml").write_text(suggestions, encoding="utf-8")
    return folder


def _suggestions_yaml(item_id: str, version: str | None = None) -> str:
    questionnaire = load_questionnaire(read_questionnaire_dir(QUESTIONNAIRE_DIR)).questionnaire
    return (
        f"questionnaire:\n  url: {questionnaire.url}\n"
        f"  version: '{version or questionnaire.version}'\n"
        f"items:\n  {item_id}: [first answer, second answer]\n"
    )


async def _suggestions_at_start(monkeypatch: pytest.MonkeyPatch, folder: Path) -> Suggestions:
    """What the started app suggests for a session asking `_ASKED_ITEM`."""
    factory = _start_without_database(monkeypatch)
    app = create_app(offline_settings().model_copy(update={"questionnaire_dir": folder}))
    async with app.router.lifespan_context(app):
        services = app.state.services
        started = await services.sessions.start(PatientId("p1"))
        async with factory() as uow:
            stored = await uow.sessions.get(started.id)
            assert stored is not None
            state = stored.state.model_copy(update={"current_item": _ASKED_ITEM})
            await uow.sessions.replace_state(
                stored.id, state, stored.questionnaire_version_id, stored.updated_at
            )
            await uow.commit()
        suggestions: Suggestions = await services.suggestions.for_session(
            PatientId("p1"), started.id
        )
    return suggestions


@pytest.mark.asyncio
async def test_app_starts_without_a_suggestions_file_and_suggests_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = _questionnaire_folder(tmp_path, None)

    got = await _suggestions_at_start(monkeypatch, folder)

    assert got == Suggestions(item_id=_ASKED_ITEM, suggestions=[])


@pytest.mark.asyncio
async def test_app_suggests_from_the_questionnaire_folders_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = _questionnaire_folder(tmp_path, _suggestions_yaml(_ASKED_ITEM))

    got = await _suggestions_at_start(monkeypatch, folder)

    assert got == Suggestions(item_id=_ASKED_ITEM, suggestions=["first answer", "second answer"])


@pytest.mark.asyncio
async def test_startup_refuses_a_broken_suggestions_file(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    folder = _questionnaire_folder(tmp_path, _suggestions_yaml("Q99.D99"))
    _start_without_database(monkeypatch)
    app = create_app(offline_settings().model_copy(update={"questionnaire_dir": folder}))

    with pytest.raises(StartupRefused) as refused:
        async with app.router.lifespan_context(app):
            pass

    assert "suggestions.yaml" in str(refused.value)
    assert isinstance(refused.value.__cause__, QuestionnaireContractError)
    assert "items.Q99.D99" in str(refused.value.__cause__)
    lines = [json.loads(x) for x in capsys.readouterr().err.splitlines() if x.startswith("{")]
    assert {"level": "error", "event": str(refused.value)} in [
        {"level": line["level"], "event": line["event"]} for line in lines
    ]
