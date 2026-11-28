"""The phase 2 engine (`run_turn`) over the real vLLM adapters, with a fake server for vLLM.

One fake server stands in for both models: replies are consumed in call order, and the
received requests are told apart by model name (A is not streamed, B is).
"""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from openai import AsyncOpenAI

from openit.adapters.llm.a_schema import build_a_schema
from openit.adapters.llm.counselor import VllmCounselor
from openit.adapters.llm.interpreter import VllmInterpreter
from openit.adapters.llm.prompts import load_system_prompts
from openit.adapters.llm.timed_counselor import TimedCounselor
from openit.adapters.questionnaire import (
    DataPhraseBook,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.domain.ports import Counselor, Ports
from openit.domain.turn.account_failure import account_failure
from openit.domain.turn_graph import run_turn
from openit.domain.types import (
    Action,
    AInput,
    FailureKind,
    Item,
    SavedValue,
    SessionState,
    SessionStatus,
    TurnFailure,
    ValueKind,
)
from tests.support.fake_openai import FakeOpenAIServer, FakeReply

ROOT = Path(__file__).resolve().parents[3]
LOADED = load_questionnaire(
    read_questionnaire_dir(ROOT / "questionnaires" / "national-health-screening")
)
QUESTIONNAIRE = LOADED.questionnaire
PROMPTS = load_system_prompts(ROOT / "model-prompts" / "national-health-screening-1118")
SCHEMA = build_a_schema(QUESTIONNAIRE)
MODEL_A = "openit-a"
MODEL_B = "openit-b"
FIRST, SECOND = QUESTIONNAIRE.items[0], QUESTIONNAIRE.items[1]
GREETING = ["안녕하세요. ", "문진을 ", "시작하겠습니다."]
QUESTION = ["다음 ", "질문입니다."]
UTTERANCE = "둘 다 해당돼요."


def _answer(item: Item) -> dict[str, SavedValue]:
    """A valid value for each field of `item`, taken from the questionnaire data."""
    values: dict[str, SavedValue] = {}
    for field in item.fields:
        match field.kind:
            case ValueKind.BOOLEAN:
                values[field.key] = True
            case ValueKind.INTEGER:
                values[field.key] = 1
            case ValueKind.DECIMAL:
                values[field.key] = 1.5
            case ValueKind.CHOICE:
                values[field.key] = field.choices[0].code
    return values


def _next_output(item: Item, next_item: Item) -> str:
    """A's output text for a NEXT that answers every field of `item`."""
    output = {
        "action": Action.NEXT.value,
        "next_item": next_item.id,
        "values": [
            {"key": key, "precision": "exact", "save": True, "status": "ANSWERED", "value": value}
            for key, value in _answer(item).items()
        ],
    }
    Draft202012Validator(SCHEMA).validate(output)
    return json.dumps(output, ensure_ascii=False)


@dataclass(frozen=True)
class Engine:
    server: FakeOpenAIServer
    ports: Ports

    def requests_to(self, model: str) -> list[dict[str, Any]]:
        return [body for body in self.server.requests if body["model"] == model]


@asynccontextmanager
async def _engine(timeout_after_first_token: float | None = None) -> AsyncIterator[Engine]:
    async with (
        FakeOpenAIServer() as server,
        AsyncOpenAI(base_url=server.base_url, api_key="test") as client,
    ):
        counselor: Counselor = VllmCounselor(client, MODEL_B, PROMPTS.counselor)
        if timeout_after_first_token is not None:
            counselor = TimedCounselor(counselor, timeout_after_first_token)
        ports = Ports(
            interpreter=VllmInterpreter(client, MODEL_A, SCHEMA, PROMPTS.interpreter),
            counselor=counselor,
            phrase_book=DataPhraseBook(LOADED),
            questionnaire=QUESTIONNAIRE,
        )
        yield Engine(server, ports)


def _first_session() -> SessionState:
    return SessionState(
        questionnaire_url=QUESTIONNAIRE.url, questionnaire_version=QUESTIONNAIRE.version
    )


def _user_content(body: dict[str, Any]) -> Any:
    system, user = body["messages"]
    assert system["role"] == "system"
    assert user["role"] == "user"
    return json.loads(user["content"])


def _system_content(body: dict[str, Any]) -> str:
    content: str = body["messages"][0]["content"]
    return content


@pytest.mark.asyncio
async def test_first_and_second_turn_over_fake_vllm() -> None:
    a_raw = _next_output(FIRST, SECOND)
    async with _engine() as engine:
        engine.server.queue(
            FakeReply(chunks=GREETING),
            FakeReply(chunks=[a_raw]),
            FakeReply(chunks=QUESTION),
        )
        first = await run_turn(_first_session(), None, engine.ports)
        second = await run_turn(first.state, UTTERANCE, engine.ports)

    # Turn 1: the greeting, from B alone.
    greeting = "".join(GREETING)
    assert first.failure is None
    assert first.reply == greeting
    assert first.state.current_item == FIRST.id
    assert first.state.last_reply == greeting
    assert first.state.saved == {}
    assert first.state.status is SessionStatus.ACTIVE
    assert first.record is not None
    assert first.record.a_input is None
    assert first.record.a_output_raw is None
    assert first.record.reply == greeting

    # Turn 2: A's NEXT is applied, then B asks the next item.
    question = "".join(QUESTION)
    assert second.failure is None
    assert second.reply == question
    assert second.state.saved == _answer(FIRST)
    assert FIRST.id in second.state.closed
    assert second.state.current_item == SECOND.id
    assert second.state.last_reply == question
    assert second.state.failure_streak == 0
    assert second.state.status is SessionStatus.ACTIVE
    assert second.record is not None
    assert second.record.a_output_raw == a_raw
    assert second.record.reply == question
    assert second.model_errors == ()

    # What the fake server received, in call order: B, A, B.
    assert [body["model"] for body in engine.server.requests] == [MODEL_B, MODEL_A, MODEL_B]
    (a_request,) = engine.requests_to(MODEL_A)
    assert _system_content(a_request) == PROMPTS.interpreter
    a_input = _user_content(a_request)
    assert set(a_input) == {"question_id", "current_question", "user_utterance", "state"}
    assert a_input["question_id"] == FIRST.id
    assert a_input["user_utterance"] == UTTERANCE
    assert second.record.a_input == AInput.model_validate(a_input)
    assert a_request["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "a_output", "schema": SCHEMA},
    }
    assert a_request["chat_template_kwargs"] == {"enable_thinking": False}
    assert not a_request.get("stream")

    b_requests = engine.requests_to(MODEL_B)
    assert len(b_requests) == 2
    for body in b_requests:
        assert body["stream"] is True
        assert _system_content(body) == PROMPTS.counselor
        assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert first.record.b_input == _user_content(b_requests[0])
    assert second.record.b_input == _user_content(b_requests[1])


@pytest.mark.asyncio
async def test_counselor_timeout_flows_to_counted_failure() -> None:
    limit = 0.2
    async with _engine(timeout_after_first_token=limit) as engine:
        engine.server.queue(
            FakeReply(chunks=GREETING),
            FakeReply(chunks=[_next_output(FIRST, SECOND)]),
            FakeReply(chunks=QUESTION, chunk_delay=limit * 10),
        )
        first = await run_turn(_first_session(), None, engine.ports)
        start = first.state
        second = await run_turn(start, UTTERANCE, engine.ports)

    failure = TurnFailure(kind=FailureKind.TIMEOUT_AFTER_FIRST_TOKEN)
    assert first.failure is None
    assert second.failure == failure
    assert failure.counted
    # The turn-start state with only the failure counted: A's values are thrown away (Q72).
    assert second.state == account_failure(start, failure)
    assert second.state.failure_streak == 1
    assert second.state.saved == {}
    assert second.reply is None
    assert second.record is None
    (record,) = second.model_errors
    assert record.kind is FailureKind.TIMEOUT_AFTER_FIRST_TOKEN
    assert record.raw_output == QUESTION[0]
