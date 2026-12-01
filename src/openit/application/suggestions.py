"""Ready-made answers for the item a session is asking (Q102).

A screen help, so it never stands in the way of the questionnaire: a session that is not
active or asks no item has none, and a suggester that fails or runs past the time limit
gives none instead of an error. Someone else's session is refused as every other read is.
"""

import asyncio
import builtins
import logging
from typing import Final
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from openit.application.errors import SessionNotFound
from openit.domain.ports import Suggester, SuggestionInput, UnitOfWorkFactory
from openit.domain.types import PatientId, SessionStatus

_log = logging.getLogger(__name__)

# A file lookup takes no time; the limit is for an implementation that calls a model.
SUGGESTION_SECONDS: Final = 2.0


class Suggestions(BaseModel):
    model_config = ConfigDict(frozen=True)

    # The item being asked; None when the session asks none.
    item_id: str | None
    suggestions: builtins.list[str]


class SuggestionService:
    def __init__(
        self,
        uow_factory: UnitOfWorkFactory,
        suggester: Suggester,
        timeout_seconds: float = SUGGESTION_SECONDS,
    ) -> None:
        self._uow_factory = uow_factory
        self._suggester = suggester
        self._timeout_seconds = timeout_seconds

    async def for_session(self, patient: PatientId, session_id: UUID) -> Suggestions:
        async with self._uow_factory() as uow:
            session = await uow.sessions.get(session_id)
        if session is None or session.owner_id != patient:
            raise SessionNotFound
        state = session.state
        if state.status is not SessionStatus.ACTIVE or state.current_item is None:
            return Suggestions(item_id=None, suggestions=[])
        request = SuggestionInput(
            questionnaire_url=state.questionnaire_url,
            questionnaire_version=state.questionnaire_version,
            item_id=state.current_item,
            state=state,
        )
        try:
            async with asyncio.timeout(self._timeout_seconds):
                texts = await self._suggester.suggest(request)
        except Exception as error:
            # The class name only: a message could carry the patient's answers.
            _log.warning(
                "suggestions failed",
                extra={
                    "session_id": str(session_id),
                    "error_kind": f"suggester:{type(error).__name__}",
                },
            )
            texts = ()
        return Suggestions(item_id=state.current_item, suggestions=list(texts))
