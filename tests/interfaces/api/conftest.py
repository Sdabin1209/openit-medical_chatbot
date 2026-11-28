from collections.abc import AsyncIterator
from typing import Any

import httpx
import pytest_asyncio
from fastapi import FastAPI, Header

from openit.adapters.queue.local import LocalTurnSlots
from openit.application.sessions import SessionService
from openit.domain.ports import Counselor, Interpreter
from openit.domain.types import PatientId, SessionState, StoredSession
from openit.interfaces.api.app import create_api
from openit.interfaces.api.services import Services
from tests.application.test_turns import Setup

OWNER = PatientId("p1")


class ApiSetup:
    """A real API over the memory unit of work, the real questionnaire and scripted engines."""

    def __init__(self, setup: Setup) -> None:
        self.setup = setup

    async def put(self, state: SessionState | None = None, **kw: Any) -> StoredSession:
        """A stored session owned by the default test patient."""
        return await self.setup.put(state, owner=kw.pop("owner", OWNER), **kw)

    def app(
        self, interpreter: Interpreter | None = None, counselor: Counselor | None = None
    ) -> FastAPI:
        s = self.setup

        async def patient(x_test_patient: str = Header(default="p1")) -> PatientId:
            return PatientId(x_test_patient)

        async def ready() -> dict[str, bool]:
            return {}

        services = Services(
            sessions=SessionService(s.factory, s.questionnaires, s.clock),
            turns=s.service(interpreter, counselor, LocalTurnSlots(1)),
            readiness=ready,
        )
        return create_api(services, patient_dependency=patient)


@pytest_asyncio.fixture
async def api() -> AsyncIterator[ApiSetup]:
    yield ApiSetup(await Setup().open())


def client_for(app: FastAPI) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url="http://test")
