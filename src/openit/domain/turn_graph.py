"""The turn graph (design §5), `run_turn`, which runs one turn and packs its result, and
`run_revisit`, which runs a revisit (Q97) the same way."""

import operator
from collections.abc import Callable, Mapping
from functools import cache
from typing import Annotated, Any, Literal, Protocol, TypedDict, cast

from langgraph.graph import START, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.runtime import Runtime
from pydantic import BaseModel

from openit.domain.ports import PhraseRenderError, Ports
from openit.domain.revisit import reopen
from openit.domain.turn.account_failure import (
    AccountFailureIn,
    account_failure_node,
    reset_failures,
)
from openit.domain.turn.apply_values import ApplyValuesIn, apply_values_node
from openit.domain.turn.counsel import CounselIn, counsel_node
from openit.domain.turn.counselor_input import CounselorInputIn, counselor_input_node
from openit.domain.turn.count_reasks import CountReasksIn, count_reasks_node
from openit.domain.turn.interpret import InterpretIn, interpret_node
from openit.domain.turn.interpreter_input import InterpreterInputIn, interpreter_input_node
from openit.domain.turn.next_item import NextItemIn, next_item_node
from openit.domain.turn.record_unbuildable import RecordUnbuildableIn, record_unbuildable_node
from openit.domain.types import (
    AInput,
    AOutput,
    FailureKind,
    ModelErrorRecord,
    SessionState,
    SessionStatus,
    TurnFailure,
    TurnRecord,
    TurnResult,
)


class TurnState(TypedDict, total=False):
    """The graph's channels. `session` is the turn-start state and is never written."""

    session: SessionState
    utterance: str | None
    a_input: AInput
    a_output: AOutput
    a_output_raw: str
    failure: TurnFailure
    unbuildable_detail: str
    model_errors: Annotated[list[ModelErrorRecord], operator.add]
    updated_session: SessionState
    reask_item: str | None
    limit_skip: bool
    next_item_id: str
    revisit_item: str
    b_input: dict[str, object] | None
    reply: str | None


# --- Graph glue: failures the nodes leave to the graph -------------------------------


class _GuardedNode[In](Protocol):
    # `runtime` by name: LangGraph passes the Runtime to the parameter called so.
    def __call__(self, state: In, runtime: Runtime[Ports]) -> BaseModel | dict[str, object]: ...


class _ReadsAOutput(Protocol):
    @property
    def a_output(self) -> AOutput: ...


# A's output names an item or field the questionnaire data does not have, so the turn
# cannot be built: counted, recorded with `detail`, not retried (Q64).
def _unbuildable(detail: str) -> dict[str, object]:
    return {"failure": TurnFailure(kind=FailureKind.UNBUILDABLE), "unbuildable_detail": detail}


def _unbuildable_on_a_key[In: _ReadsAOutput](
    node: Callable[[In, Runtime[Ports]], BaseModel],
) -> _GuardedNode[In]:
    """`node`, with a KeyError on one of A's keys turned into UNBUILDABLE.

    A KeyError on any other key comes from the questionnaire data itself (for example an
    enable condition naming a missing field) and propagates: it is not A's output (Q64).
    """

    def guarded(state: In, runtime: Runtime[Ports]) -> BaseModel | dict[str, object]:
        try:
            return node(state, runtime)
        except KeyError as error:
            output = state.a_output
            a_keys = {value.key for value in output.values} | set(output.targets or ())
            if not error.args or error.args[0] not in a_keys:
                raise
            return _unbuildable(str(error.args[0]))

    return guarded


def _unbuildable_on_render_error[In](
    node: Callable[[In, Runtime[Ports]], BaseModel],
) -> _GuardedNode[In]:
    """`node`, with a PhraseRenderError (no phrase data for an item or field) turned into
    UNBUILDABLE: B's input cannot be built (Q64)."""

    def guarded(state: In, runtime: Runtime[Ports]) -> BaseModel | dict[str, object]:
        try:
            return node(state, runtime)
        except PhraseRenderError as error:
            return _unbuildable(str(error))

    return guarded


# --- Routers --------------------------------------------------------------------------
# They spell out "__end__": LangGraph's END is typed `str`, so it cannot be a Literal member.


def _route_start(state: TurnState) -> Literal["counselor_input", "interpreter_input"]:
    # The first turn has no counselor reply yet and goes straight to START (Q76); a
    # revisit goes straight to its REASK, A is not called (Q97).
    if state.get("revisit_item") is not None or state["session"].last_reply is None:
        return "counselor_input"
    return "interpreter_input"


def _route_after_interpret(state: TurnState) -> Literal["account_failure", "apply_values"]:
    return "account_failure" if state.get("failure") is not None else "apply_values"


def _route_after_apply_values(state: TurnState) -> Literal["record_unbuildable", "count_reasks"]:
    return "record_unbuildable" if state.get("failure") is not None else "count_reasks"


def _route_after_count_reasks(state: TurnState) -> Literal["record_unbuildable", "next_item"]:
    return "record_unbuildable" if state.get("failure") is not None else "next_item"


def _route_after_counselor_input(
    state: TurnState,
) -> Literal["record_unbuildable", "counsel", "__end__"]:
    if state.get("failure") is not None:
        return "record_unbuildable"
    # No B input: the fixed closing sentence is the reply (requirements §4).
    return "__end__" if state.get("b_input") is None else "counsel"


def _route_after_counsel(state: TurnState) -> Literal["account_failure", "__end__"]:
    return "account_failure" if state.get("failure") is not None else "__end__"


# --- Graph and run_turn ---------------------------------------------------------------


def build_turn_graph() -> CompiledStateGraph[TurnState, Ports, TurnState, TurnState]:
    graph = StateGraph(TurnState, context_schema=Ports)
    graph.add_node("interpreter_input", interpreter_input_node, input_schema=InterpreterInputIn)
    graph.add_node("interpret", interpret_node, input_schema=InterpretIn)
    graph.add_node(
        "apply_values", _unbuildable_on_a_key(apply_values_node), input_schema=ApplyValuesIn
    )
    graph.add_node(
        "count_reasks", _unbuildable_on_a_key(count_reasks_node), input_schema=CountReasksIn
    )
    graph.add_node("next_item", next_item_node, input_schema=NextItemIn)
    graph.add_node(
        "counselor_input",
        _unbuildable_on_render_error(counselor_input_node),
        input_schema=CounselorInputIn,
    )
    graph.add_node("counsel", counsel_node, input_schema=CounselIn)
    graph.add_node("record_unbuildable", record_unbuildable_node, input_schema=RecordUnbuildableIn)
    graph.add_node("account_failure", account_failure_node, input_schema=AccountFailureIn)

    graph.add_conditional_edges(START, _route_start)
    graph.add_edge("interpreter_input", "interpret")
    graph.add_conditional_edges("interpret", _route_after_interpret)
    graph.add_conditional_edges("apply_values", _route_after_apply_values)
    graph.add_conditional_edges("count_reasks", _route_after_count_reasks)
    graph.add_edge("next_item", "counselor_input")
    graph.add_conditional_edges("counselor_input", _route_after_counselor_input)
    graph.add_conditional_edges("counsel", _route_after_counsel)
    graph.add_edge("record_unbuildable", "account_failure")
    graph.set_finish_point("account_failure")
    return graph.compile()


@cache
def _turn_graph() -> CompiledStateGraph[TurnState, Ports, TurnState, TurnState]:
    return build_turn_graph()


async def run_turn(
    state: SessionState,
    utterance: str | None,
    ports: Ports,
    emit: Callable[[Mapping[str, object]], None] | None = None,
) -> TurnResult:
    """Run one turn on `state`. Token and model-error events go to `emit` as they come.

    The session must be ACTIVE: an ENDED, ABORTED or CLOSED one takes no more turns. The first
    turn (no `last_reply`) takes no utterance; every later turn needs one.
    A failed turn returns the turn-start state with only the failure counted (Q72); a
    successful one returns the new state with the streak reset (Q69) and its record.

    Model-error records reach the caller twice: in `TurnResult.model_errors` and as
    "model_error" events through `emit`. Store one source, never both. When `run_turn`
    returns, use `TurnResult.model_errors`; use the collected events only when the turn
    was cancelled (the 20 s first-token budget, design 10.1) and no result came back.
    """
    if state.status is not SessionStatus.ACTIVE:
        raise ValueError(f"a turn needs an active session, not {state.status.value}")
    first_turn = state.last_reply is None
    if first_turn and utterance is not None:
        raise ValueError("the first turn starts without a patient utterance")
    if not first_turn and utterance is None:
        raise ValueError("a turn after the first needs the patient utterance")

    return await _run({"session": state, "utterance": utterance}, ports, emit)


async def run_revisit(
    state: SessionState,
    item_id: str,
    ports: Ports,
    emit: Callable[[Mapping[str, object]], None] | None = None,
) -> TurnResult:
    """Ask the finished item `item_id` again: one turn without A (Q97).

    The session must be ACTIVE or ENDED (ValueError otherwise), and `item_id` one of
    `revisitable_items` (ItemNotRevisitable otherwise, before anything runs). The item
    is reopened (`reopen`) and B gets its REASK input (`build_revisit_input`), whose
    `user_utterance` is the data's revisit phrase. Success, failure, `emit` and the
    model-error records are as in `run_turn`; the record has no A input or output. A
    failed revisit returns the turn-start state: the item stays closed, an ended
    session stays ended, and its failure is not counted there (spec item 3).
    """
    if state.status not in (SessionStatus.ACTIVE, SessionStatus.ENDED):
        raise ValueError(f"a revisit needs an active or ended session, not {state.status.value}")
    reopened = reopen(state, ports.questionnaire, item_id)
    turn_input: TurnState = {"session": state, "updated_session": reopened, "revisit_item": item_id}
    return await _run(turn_input, ports, emit)


async def _run(
    turn_input: TurnState,
    ports: Ports,
    emit: Callable[[Mapping[str, object]], None] | None,
) -> TurnResult:
    """Run the graph on `turn_input` and pack its result (see `run_turn`)."""
    final: dict[str, Any] = {}
    async for mode, chunk in _turn_graph().astream(
        turn_input, context=ports, stream_mode=["custom", "values"]
    ):
        if mode == "custom":
            if emit is not None:
                emit(cast(Mapping[str, object], chunk))
        else:
            final = cast(dict[str, Any], chunk)

    # From the state only: the stream copies of these records went to `emit`.
    model_errors = tuple(cast(list[ModelErrorRecord], final.get("model_errors", [])))
    updated = cast(SessionState, final["updated_session"])
    failure = cast(TurnFailure | None, final.get("failure"))
    if failure is not None:
        return TurnResult(
            state=updated, reply=None, failure=failure, record=None, model_errors=model_errors
        )

    reply = cast(str, final["reply"])
    record = TurnRecord(
        a_input=final.get("a_input"),
        a_output_raw=final.get("a_output_raw"),
        b_input=final.get("b_input"),
        reply=reply,
    )
    # The closing path skips B, so `last_reply` is set here for it too.
    new_state = reset_failures(updated.model_copy(update={"last_reply": reply}))
    return TurnResult(
        state=new_state, reply=reply, failure=None, record=record, model_errors=model_errors
    )
