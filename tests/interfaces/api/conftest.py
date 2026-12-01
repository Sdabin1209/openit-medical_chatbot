from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any

import httpx
import pytest_asyncio
from fastapi import FastAPI, Header
from limits.storage import MemoryStorage

from openit.adapters.queue.local import LocalTurnSlots
from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService
from openit.application.sessions import SessionService
from openit.application.suggestions import SuggestionService
from openit.domain.ports import Counselor, Interpreter, Suggester, SuggestionInput
from openit.domain.types import PatientId, SessionState, StoredSession
from openit.interfaces.api.app import create_api
from openit.interfaces.api.rate_limit import RateLimits
from openit.interfaces.api.services import Services
from tests.application.test_turns import Setup
from tests.support.fake_identity import FakeIdentityProvider

OWNER = PatientId("p1")
ROLE = "patient"


class NoSuggestions:
    async def suggest(self, request: SuggestionInput) -> tuple[str, ...]:
        return ()


class ApiSetup:
    """A real API over the memory unit of work, the real questionnaire, scripted engines
    and the fake identity provider."""

    def __init__(self, setup: Setup) -> None:
        self.setup = setup
        self.idp = FakeIdentityProvider(clock=setup.clock)
        self.auth = AuthService(setup.factory, self.idp, setup.clock, patient_role=ROLE)
        self.api_keys = ApiKeyService(setup.factory, self.idp, setup.clock)

    async def put(self, state: SessionState | None = None, **kw: Any) -> StoredSession:
        """A stored session owned by the default test patient."""
        return await self.setup.put(state, owner=kw.pop("owner", OWNER), **kw)

    def services(
        self,
        interpreter: Interpreter | None = None,
        counselor: Counselor | None = None,
        suggester: Suggester | None = None,
    ) -> Services:
        s = self.setup

        async def ready() -> dict[str, bool]:
            return {}

        return Services(
            sessions=SessionService(s.factory, s.questionnaires, s.clock),
            turns=s.service(interpreter, counselor, LocalTurnSlots(1)),
            auth=self.auth,
            api_keys=self.api_keys,
            readiness=ready,
            rate_limits=RateLimits(MemoryStorage()),
            api_key_issue_max_session=timedelta(minutes=10),
            suggestions=SuggestionService(s.factory, suggester or NoSuggestions()),
        )

    def app(
        self, interpreter: Interpreter | None = None, counselor: Counselor | None = None
    ) -> FastAPI:
        """The API with the patient taken from the `X-Test-Patient` header."""

        async def patient(x_test_patient: str = Header(default="p1")) -> PatientId:
            return PatientId(x_test_patient)

        return create_api(self.services(interpreter, counselor), patient_dependency=patient)

    def authenticating_app(
        self,
        interpreter: Interpreter | None = None,
        counselor: Counselor | None = None,
        suggester: Suggester | None = None,
    ) -> FastAPI:
        """The API with its real credential checks against the fake identity provider."""
        return create_api(self.services(interpreter, counselor, suggester))


@pytest_asyncio.fixture
async def api() -> AsyncIterator[ApiSetup]:
    yield ApiSetup(await Setup().open())


def client_for(app: FastAPI) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")
