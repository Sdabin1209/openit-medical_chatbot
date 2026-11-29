"""The services the routers use, as the app factory or its lifespan puts them on `app.state`."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import cast

from fastapi import Request

from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService
from openit.application.sessions import SessionService
from openit.application.turns import TurnService


@dataclass(frozen=True)
class Services:
    sessions: SessionService
    turns: TurnService
    auth: AuthService
    api_keys: ApiKeyService
    readiness: Callable[[], Awaitable[dict[str, bool]]]


def get_services(request: Request) -> Services:
    return cast(Services, request.app.state.services)
