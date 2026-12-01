"""The FastAPI app factory and the composition root that wires it from settings."""

import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Final
from urllib.parse import quote

import httpx
from fastapi import FastAPI
from limits.storage import MemoryStorage
from openai import AsyncOpenAI, DefaultAsyncHttpxClient
from prometheus_client import CollectorRegistry
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from starlette.middleware.sessions import SessionMiddleware
from starlette.types import ASGIApp

from openit.adapters.clock import SystemClock
from openit.adapters.db.migrate import is_at_head
from openit.adapters.db.unit_of_work import sql_uow_factory
from openit.adapters.keycloak.provider import KeycloakIdentityProvider
from openit.adapters.llm.a_schema import build_a_schema
from openit.adapters.llm.counselor import VllmCounselor
from openit.adapters.llm.interpreter import VllmInterpreter
from openit.adapters.llm.prompts import load_system_prompts
from openit.adapters.llm.timed_counselor import TimedCounselor
from openit.adapters.questionnaire.errors import QuestionnaireContractError
from openit.adapters.questionnaire.file_suggestions import FileSuggester
from openit.adapters.questionnaire.loader import read_questionnaire_dir
from openit.adapters.questionnaire.reader import DataQuestionnaireReader
from openit.adapters.queue.local import LocalTurnSlots
from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService, WebIdentity
from openit.application.errors import QuestionnaireVersionConflict
from openit.application.model_errors import ModelErrorService
from openit.application.questionnaires import QuestionnaireService
from openit.application.sessions import SessionService
from openit.application.suggestions import SuggestionService
from openit.application.turns import TurnService
from openit.domain.ports import Ports
from openit.domain.types import PatientId, QuestionnaireContent
from openit.interfaces.api.account import router as account_router
from openit.interfaces.api.auth import api_patient, web_patient, web_patient_id
from openit.interfaces.api.cache_control import NoStoreMiddleware
from openit.interfaces.api.health import READINESS_TIMEOUT_SECONDS
from openit.interfaces.api.health import router as health_router
from openit.interfaces.api.login import (
    LOGIN_COOKIE,
    LOGIN_SECONDS,
    LoginFlow,
    OidcSettings,
    login_router,
    logout_router,
)
from openit.interfaces.api.method_bound import BoundMethodMiddleware
from openit.interfaces.api.problems import register_problem_handlers
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.api.request_id import RequestIdMiddleware
from openit.interfaces.api.security_headers import SecurityHeadersMiddleware
from openit.interfaces.api.services import Services
from openit.interfaces.api.sessions import session_router
from openit.interfaces.api.suggestions import router as suggestions_router
from openit.interfaces.api.turns import turn_router
from openit.interfaces.api.web import INDEX_FILE, mount_web
from openit.interfaces.logging import configure_logging
from openit.interfaces.settings import AppSettings

_log = logging.getLogger(__name__)

# The output caps the adapters send by default (phase 3 design §11.1, §11.8). The
# prompt-token warning is max-model-len minus the cap (phase 3 design §11.1).
_A_MAX_TOKENS: Final = 800
_B_MAX_TOKENS: Final = 152
# The maintenance runs at startup and then once a day (design §10; phase 5 design §5,
# §15.10).
_MAINTENANCE_INTERVAL_SECONDS: Final = 86400.0

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]
# One maintenance step: the fixed message logged when it fails, and the step itself.
Job = tuple[str, Callable[[], Awaitable[object]]]

# Fixed operator messages: they say what to do and name no data (ruling R19).
_SCHEMA_BEHIND_HEAD: Final = (
    "the database schema is not at the latest migration;"
    " run `openit-admin db upgrade` before starting the service"
)
_VERSION_CONFLICT: Final = (
    "the configured questionnaire's url and version are registered with different content;"
    " to change the content, raise the version in all three questionnaire files"
)
_NO_WEB_INDEX: Final = "OPENIT_WEB_DIR is set but has no index.html; build the web app first"
_BROKEN_SUGGESTIONS: Final = (
    "suggestions.yaml in the questionnaire folder breaks its contract;"
    " fix it, or delete it to show no suggestions"
)


class StartupRefused(RuntimeError):
    """The service does not start. The message is a fixed English text for the operator;
    the original error, if there is one, is the cause."""


def logging_lifespan(inner: Lifespan | None = None) -> Lifespan:
    """Re-apply the log setup at startup, after uvicorn has configured its own loggers."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        configure_logging()
        if inner is None:
            yield
        else:
            async with inner(app):
                yield

    return lifespan


class _ApiApp(FastAPI):
    """FastAPI with the response-header middleware outside Starlette's
    ServerErrorMiddleware (ruling R12).

    `add_middleware` would put them inside it, where the 500 it builds for an unhandled
    exception gets neither header and its log line no request ID."""

    def build_middleware_stack(self) -> ASGIApp:
        docs = frozenset(path for path in (self.docs_url, self.redoc_url) if path is not None)
        inner = BoundMethodMiddleware(super().build_middleware_stack())
        secured = SecurityHeadersMiddleware(inner, without_policy=docs)
        return RequestIdMiddleware(NoStoreMiddleware(secured))


def create_api(
    services: Services | None = None,
    *,
    patient_dependency: Callable[..., Awaitable[PatientId]] | None = None,
    web_identity_dependency: Callable[..., Awaitable[WebIdentity]] | None = None,
    oidc: OidcSettings | None = None,
    lifespan: Lifespan | None = None,
    expose_api_docs: bool = False,
    account_console_url: str | None = None,
    web_dir: Path | None = None,
) -> FastAPI:
    """Build the app. Without `services`, the lifespan must set `app.state.services`.

    The two dependency arguments replace the credential checks, for tests only. Without
    `oidc`, `/auth/login` and `/auth/callback` are not mounted. The API docs are served
    only when `expose_api_docs` is set (design §8, ASVS 13.4.5). The web build in `web_dir`
    is served when given."""
    app = _ApiApp(
        lifespan=logging_lifespan(lifespan),
        # A slash redirect would reach the metrics with the raw path as its label.
        redirect_slashes=False,
        docs_url="/docs" if expose_api_docs else None,
        redoc_url="/redoc" if expose_api_docs else None,
        openapi_url="/openapi.json" if expose_api_docs else None,
    )
    app.state.account_console_url = account_console_url
    if services is not None:
        app.state.services = services
    if patient_dependency is not None:
        app.dependency_overrides[api_patient] = patient_dependency
    if web_identity_dependency is not None:
        app.dependency_overrides[web_patient] = web_identity_dependency
    register_problem_handlers(app)
    # The standard HTTP metrics, labelled by route template only (an unmatched path is
    # grouped), on a registry of the app's own. The proxy keeps /metrics from the outside.
    metrics = Instrumentator(registry=CollectorRegistry())
    metrics.instrument(app).expose(app, include_in_schema=False)
    app.include_router(health_router)
    # The same routes twice: bearer for API keys, cookie and CSRF for the browser.
    for prefix, patient in (
        ("/api/v1/sessions", api_patient),
        ("/account/sessions", web_patient_id),
    ):
        app.include_router(session_router(prefix, patient))
        app.include_router(turn_router(prefix, patient))
    # The web screen's chips only: no /api/v1 mount (Q102).
    app.include_router(suggestions_router)
    app.include_router(logout_router)
    app.include_router(account_router)
    if oidc is not None:
        app.state.login_flow = LoginFlow(oidc)
        # The cookie of a login in progress only; the session cookie is another one.
        app.add_middleware(
            SessionMiddleware,
            secret_key=oidc.session_secret.get_secret_value(),
            session_cookie=LOGIN_COOKIE,
            https_only=True,
            max_age=LOGIN_SECONDS,
            same_site="lax",
        )
        app.include_router(login_router)
    if web_dir is not None:
        mount_web(app, web_dir)
    return app


def vllm_models_url(base_url: str) -> str:
    """The readiness probe: `/v1/models` answers 401 to a wrong key, while vLLM's /health
    answers 200 without one (phase 7b design §10)."""
    return base_url.rstrip("/").removesuffix("/v1") + "/v1/models"


def _vllm_client(base_url: str, api_key: SecretStr | None) -> AsyncOpenAI:
    """The SDK follows redirects by default; a model server never needs one, and a
    followed one would send the patient's words elsewhere (ASVS 15.3.2)."""
    return AsyncOpenAI(
        base_url=base_url,
        api_key="EMPTY" if api_key is None else api_key.get_secret_value(),
        http_client=DefaultAsyncHttpxClient(follow_redirects=False),
    )


def _questionnaire_content(directory: Path) -> QuestionnaireContent:
    files = read_questionnaire_dir(directory)
    return QuestionnaireContent(
        questionnaire_json=files.questionnaire_json,
        phrases_yaml=files.phrases_yaml,
        phrase_tables_yaml=files.phrase_tables_yaml,
    )


def _readiness(
    engine: AsyncEngine,
    http: httpx.AsyncClient,
    a_url: str,
    b_url: str,
    api_key: SecretStr | None,
    *,
    timeout: float = READINESS_TIMEOUT_SECONDS,
) -> Callable[[], Awaitable[dict[str, bool]]]:
    async def database() -> bool:
        # An unreachable host would hold the probe for the driver's connect timeout
        # (asyncpg: 60 s); past `timeout` the database counts as down.
        try:
            async with asyncio.timeout(timeout), engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception:
            return False
        return True

    headers = {} if api_key is None else {"Authorization": f"Bearer {api_key.get_secret_value()}"}

    async def vllm(models_url: str) -> bool:
        try:
            response = await http.get(models_url, headers=headers)
        except Exception:
            return False
        return response.status_code == 200

    async def readiness() -> dict[str, bool]:
        db, a, b = await asyncio.gather(
            database(), vllm(vllm_models_url(a_url)), vllm(vllm_models_url(b_url))
        )
        return {"database": db, "vllm_a": a, "vllm_b": b}

    return readiness


async def _maintain_daily(jobs: Sequence[Job]) -> None:
    """Run every job in turn, then again after the interval; a failed job stops none."""
    while True:
        for failure, job in jobs:
            try:
                await job()
            except Exception as error:
                # The class name only: a message could carry stored values (design §15.16).
                _log.warning(failure, extra={"error_kind": f"internal:{type(error).__name__}"})
        await asyncio.sleep(_MAINTENANCE_INTERVAL_SECONDS)


async def _stop(task: asyncio.Task[None]) -> None:
    task.cancel()
    with contextlib.suppress(asyncio.CancelledError):
        await task


async def _start(app: FastAPI, settings: AppSettings, stack: AsyncExitStack) -> None:
    """Open the database, register the configured questionnaire, and build the model
    adapters and the services onto `app.state`; `stack` closes whatever was opened."""
    database_url = settings.database_url.get_secret_value()
    engine = create_async_engine(database_url)
    stack.push_async_callback(engine.dispose)
    if not await is_at_head(database_url):
        raise StartupRefused(_SCHEMA_BEHIND_HEAD)
    uow_factory = sql_uow_factory(engine)
    clock = SystemClock()
    questionnaires = QuestionnaireService(uow_factory, DataQuestionnaireReader(), clock)
    try:
        active = await questionnaires.activate(_questionnaire_content(settings.questionnaire_dir))
    except QuestionnaireVersionConflict as conflict:
        raise StartupRefused(_VERSION_CONFLICT) from conflict
    # Ruling R7: activation first, then every lease left by a stopped process
    # goes, all before the routes serve (design §15.1).
    async with uow_factory() as uow:
        await uow.sessions.clear_all_locks()
        await uow.commit()

    # The ready-made answers (Q102): from the folder's optional file; a model-written
    # implementation of the same port would be chosen here instead.
    try:
        suggester = FileSuggester.load(settings.questionnaire_dir, active.read.questionnaire)
    except QuestionnaireContractError as broken:
        raise StartupRefused(_BROKEN_SUGGESTIONS) from broken

    prompts = load_system_prompts(settings.prompts_dir)
    client_a = _vllm_client(settings.vllm_a_url, settings.vllm_api_key)
    stack.push_async_callback(client_a.close)
    client_b = _vllm_client(settings.vllm_b_url, settings.vllm_api_key)
    stack.push_async_callback(client_b.close)
    interpreter = VllmInterpreter(
        client_a,
        settings.vllm_a_model,
        build_a_schema(active.read.questionnaire),
        prompts.interpreter,
        prompt_token_warning=settings.a_max_model_len - _A_MAX_TOKENS,
    )
    # The 30 s after the first token wrap the counselor here (design §15.11).
    counselor = TimedCounselor(
        VllmCounselor(
            client_b,
            settings.vllm_b_model,
            prompts.counselor,
            prompt_token_warning=settings.b_max_model_len - _B_MAX_TOKENS,
        ),
        settings.after_first_token_seconds,
    )
    ports = Ports(
        interpreter=interpreter,
        counselor=counselor,
        phrase_book=active.read.phrase_book,
        questionnaire=active.read.questionnaire,
    )

    http = httpx.AsyncClient(timeout=READINESS_TIMEOUT_SECONDS)
    stack.push_async_callback(http.aclose)
    idp = KeycloakIdentityProvider(
        settings.keycloak_internal_url,
        settings.keycloak_realm,
        settings.web_client_id,
        settings.web_client_secret.get_secret_value(),
        settings.backend_client_id,
        settings.backend_client_secret.get_secret_value(),
    )
    stack.push_async_callback(idp.close)
    auth = AuthService(
        uow_factory,
        idp,
        clock,
        patient_role=settings.patient_role,
        idle=timedelta(minutes=settings.session_idle_minutes),
        max_age=timedelta(hours=settings.session_max_hours),
    )
    api_keys = ApiKeyService(uow_factory, idp, clock)
    rate_limits = RateLimits(MemoryStorage(), address_limits=settings.address_limits == "on")
    _log.info(f"address_limits_{settings.address_limits}")
    app.state.services = Services(
        sessions=SessionService(uow_factory, questionnaires, clock, settings.stale_lock_seconds),
        turns=TurnService(
            uow_factory,
            ports,
            LocalTurnSlots(settings.turn_concurrency),
            clock,
            first_token_budget=settings.first_token_budget_seconds,
            stale_lock_seconds=settings.stale_lock_seconds,
        ),
        auth=auth,
        api_keys=api_keys,
        readiness=_readiness(
            engine, http, settings.vllm_a_url, settings.vllm_b_url, settings.vllm_api_key
        ),
        rate_limits=rate_limits,
        api_key_issue_max_session=timedelta(minutes=settings.api_key_issue_max_session_minutes),
        suggestions=SuggestionService(uow_factory, suggester),
    )

    model_errors = ModelErrorService(uow_factory, clock, settings.model_error_retention_days)

    async def purge_rate_limits() -> None:
        rate_limits.purge()

    jobs: Sequence[Job] = (
        ("model error purge failed", model_errors.purge),
        ("session purge failed", auth.purge_sessions),
        ("API key cleanup failed", api_keys.cleanup),
        ("rate limit purge failed", purge_rate_limits),
    )
    stack.push_async_callback(_stop, asyncio.create_task(_maintain_daily(jobs)))


def _account_console_url(settings: AppSettings) -> str:
    realm = quote(settings.keycloak_realm, safe="")
    return f"{settings.keycloak_public_url.rstrip('/')}/realms/{realm}/account"


def create_app(
    settings: AppSettings,
    *,
    patient_dependency: Callable[..., Awaitable[PatientId]] | None = None,
) -> FastAPI:
    """The service app. Its lifespan opens the database, registers the configured
    questionnaire, builds the model adapters and the services, and closes them all
    again; a failed startup closes whatever it had opened before it re-raises."""
    if settings.web_dir is not None and not (settings.web_dir / INDEX_FILE).is_file():
        raise StartupRefused(_NO_WEB_INDEX)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        async with AsyncExitStack() as stack:
            try:
                await _start(app, settings, stack)
            except StartupRefused as refusal:
                # uvicorn's own report of the failure is a third-party record without
                # text; this line tells the operator why (ruling R19).
                _log.error(str(refusal), extra={"error_kind": "startup_refused"})
                raise
            except Exception as error:
                # Anything else, such as an unreachable database: the class name only,
                # since a message can carry the database URL (design §15.16).
                _log.error(
                    "startup failed", extra={"error_kind": f"startup:{type(error).__name__}"}
                )
                raise
            yield

    return create_api(
        patient_dependency=patient_dependency,
        oidc=OidcSettings(
            public_url=settings.keycloak_public_url,
            internal_url=settings.keycloak_internal_url,
            realm=settings.keycloak_realm,
            client_id=settings.web_client_id,
            client_secret=settings.web_client_secret,
            public_base_url=settings.public_base_url,
            session_secret=settings.session_secret,
        ),
        lifespan=lifespan,
        expose_api_docs=settings.expose_api_docs,
        account_console_url=_account_console_url(settings),
        web_dir=settings.web_dir,
    )


def create_app_from_env() -> FastAPI:
    """The app from `OPENIT_*` variables and `.env`; `openit-serve` runs it as a factory."""
    return create_app(AppSettings())  # type: ignore[call-arg]
