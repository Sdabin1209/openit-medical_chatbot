"""The services the routers use, as the app factory or its lifespan puts them on `app.state`."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, cast

from fastapi import Depends, Request

from openit.application.api_keys import ApiKeyService
from openit.application.auth import AuthService
from openit.application.sessions import SessionService
from openit.application.suggestions import SuggestionService
from openit.application.turns import TurnService
from openit.interfaces.api.rate_limit import RateLimits


@dataclass(frozen=True)
class Services:
    sessions: SessionService
    turns: TurnService
    auth: AuthService
    api_keys: ApiKeyService
    readiness: Callable[[], Awaitable[dict[str, bool]]]
    rate_limits: RateLimits
    # How recent the web login must be to issue an API key (ASVS 7.5.1).
    api_key_issue_max_session: timedelta
    # Ready-made answers for the asked item, for the web screen only (Q102).
    suggestions: SuggestionService


def get_services(request: Request) -> Services:
    return cast(Services, request.app.state.services)


ServicesDep = Annotated[Services, Depends(get_services)]
