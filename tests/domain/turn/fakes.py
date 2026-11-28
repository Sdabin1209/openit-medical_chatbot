"""Test doubles and helpers for the turn nodes: scripted A and B, questionnaires, a node runner."""

from collections import deque
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, cast

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from openit.adapters.questionnaire.loader import (
    LoadedQuestionnaire,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.adapters.questionnaire.phrase_book import DataPhraseBook
from openit.domain.ports import Counselor, CounselorError, Interpreter, InterpreterError, Ports
from openit.domain.types import (
    Action,
    AInput,
    AOutput,
    AValue,
    PendingReask,
    Questionnaire,
    SavedValue,
    SessionState,
)

_REPO = Path(__file__).resolve().parents[3]
MINI_DIR = _REPO / "tests" / "adapters" / "questionnaire" / "fixtures" / "mini"
NATIONAL_DIR = _REPO / "questionnaires" / "national-health-screening"


def load_mini() -> LoadedQuestionnaire:
    return load_questionnaire(read_questionnaire_dir(MINI_DIR))


def load_national() -> LoadedQuestionnaire:
    return load_questionnaire(read_questionnaire_dir(NATIONAL_DIR))


def make_session(
    questionnaire: Questionnaire,
    current_item: str,
    saved: dict[str, SavedValue] | None = None,
    *,
    closed: frozenset[str] = frozenset(),
    blank_reasons: dict[str, str] | None = None,
    reask_item: str | None = None,
    reask_count: int = 0,
    pending: PendingReask | None = None,
) -> SessionState:
    """A session in the middle of a normal turn: it has a current item and a last reply."""
    return SessionState(
        questionnaire_url=questionnaire.url,
        questionnaire_version=questionnaire.version,
        saved=saved or {},
        blank_reasons=blank_reasons or {},
        closed=closed,
        current_item=current_item,
        last_reply="counselor said this",
        reask_item=reask_item,
        reask_count=reask_count,
        pending=pending,
    )


def a_value(
    key: str, value: SavedValue | None, *, save: bool = True, status: str = "ANSWERED"
) -> AValue:
    return AValue(key=key, value=value, precision="exact", status=status, save=save)


def a_output(
    action: Action,
    *values: AValue,
    targets: tuple[str, ...] | None = None,
    reason: str | None = None,
) -> AOutput:
    """An interpreter output; `next_item` is a fixed dummy because the engine ignores it (Q75)."""
    return AOutput(
        values=values, action=action, reason=reason, targets=targets, next_item="IGNORED"
    )


InterpreterStep = tuple[AOutput, str] | InterpreterError


class FakeInterpreter:
    """Returns or raises the queued steps in order, one per call, and keeps every input."""

    def __init__(self, *steps: InterpreterStep) -> None:
        self._steps: deque[InterpreterStep] = deque(steps)
        self.calls: list[AInput] = []

    async def interpret(self, a_input: AInput) -> tuple[AOutput, str]:
        self.calls.append(a_input)
        if not self._steps:
            raise AssertionError("FakeInterpreter called more often than scripted")
        step = self._steps.popleft()
        if isinstance(step, InterpreterError):
            raise step
        return step


CounselorReply = Sequence[str | CounselorError]


class FakeCounselor:
    """Each call streams the next queued reply: its tokens in order, raising an error where
    the reply holds one (so an error after some tokens is a failure after the first token)."""

    def __init__(self, *replies: CounselorReply) -> None:
        self._replies: deque[CounselorReply] = deque(replies)
        self.calls: list[Mapping[str, object]] = []

    def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        self.calls.append(b_input)
        if not self._replies:
            raise AssertionError("FakeCounselor called more often than scripted")
        return _play(self._replies.popleft())


async def _play(reply: CounselorReply) -> AsyncIterator[str]:
    for step in reply:
        if isinstance(step, CounselorError):
            raise step
        yield step


def make_ports(
    loaded: LoadedQuestionnaire,
    interpreter: Interpreter | None = None,
    counselor: Counselor | None = None,
) -> Ports:
    return Ports(
        interpreter=interpreter or FakeInterpreter(),
        counselor=counselor or FakeCounselor(),
        phrase_book=DataPhraseBook(loaded),
        questionnaire=loaded.questionnaire,
    )


async def run_node(
    state_schema: type[Any],
    node: Callable[..., Any],
    input_schema: type[BaseModel],
    values: Mapping[str, object],
    ports: Ports,
) -> tuple[dict[str, Any], list[Mapping[str, object]]]:
    """Run one node in a one-node graph the way the turn graph attaches it.

    Returns the final state and the custom stream events the node wrote.
    """
    graph = StateGraph(state_schema, context_schema=Ports)
    graph.add_node("node", node, input_schema=input_schema)
    graph.add_edge(START, "node")
    graph.add_edge("node", END)
    final: dict[str, Any] = {}
    events: list[Mapping[str, object]] = []
    async for mode, chunk in graph.compile().astream(
        dict(values), context=ports, stream_mode=["custom", "values"]
    ):
        if mode == "custom":
            events.append(cast(Mapping[str, object], chunk))
        else:
            final = cast(dict[str, Any], chunk)
    return final, events
