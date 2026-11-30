"""The events a turn stream yields to the API (phase 4 design §7, §15.7, §15.20)."""

from dataclasses import dataclass
from enum import StrEnum

from openit.domain.types import SessionStatus


class TurnErrorKind(StrEnum):
    """Every `FailureKind`, plus the two ways a turn ends that are not the engine's."""

    FORMAT_VIOLATION = "format_violation"
    SERVER_ERROR = "server_error"
    NO_RESPONSE = "no_response"
    TIMEOUT_AFTER_FIRST_TOKEN = "timeout_after_first_token"
    TRUNCATED = "truncated"
    UNBUILDABLE = "unbuildable"
    INTERNAL = "internal"
    CLIENT_DISCONNECTED = "client_disconnected"


@dataclass(frozen=True)
class Waiting:
    """Every turn slot is taken; the turn waits in the queue (requirements §6)."""


@dataclass(frozen=True)
class Token:
    """A piece of the counselor's reply, as it streams."""

    text: str


@dataclass(frozen=True)
class Done:
    """The turn succeeded and is saved."""

    reply: str
    status: SessionStatus


@dataclass(frozen=True)
class Failed:
    """The turn failed and was discarded. `retryable`: the same request may be sent
    again: a turn's utterance while the session stays active (Q20, design §15.7), a
    revisit while the session is active or ended (Q97). `counted`: the failure raised
    the session's failure streak; a failed revisit on an ended session does not."""

    kind: TurnErrorKind
    counted: bool
    retryable: bool
    failure_streak: int
    status: SessionStatus


TurnEvent = Waiting | Token | Done | Failed
