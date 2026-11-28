import json
import logging
import socket
from types import MappingProxyType
from typing import Any, NoReturn

import httpx2
import openai
import pytest
from openai import AsyncOpenAI
from openai.resources.chat.completions import AsyncCompletions

from openit.adapters.llm.interpreter import VllmInterpreter
from openit.adapters.llm.serialization import dump_model_input
from openit.domain.ports import InterpreterError
from openit.domain.types import Action, AInput, FailureKind, StateEntry
from tests.support.fake_openai import FakeOpenAIServer, FakeReply

SYSTEM = "system prompt"
SCHEMA: dict[str, Any] = {"type": "object", "properties": {"action": {"type": "string"}}}
A_INPUT = AInput(
    question_id="q1",
    current_question="question",
    user_utterance="answer",
    state={"k": StateEntry(status="EMPTY", value=None)},
)
VALID = {
    "action": "NEXT",
    "next_item": "q2",
    "values": [{"key": "k", "value": 1, "precision": "EXACT", "status": "OK", "save": True}],
}
VALID_JSON = json.dumps(VALID)


def _client(server: FakeOpenAIServer, max_retries: int = 0) -> AsyncOpenAI:
    return AsyncOpenAI(base_url=server.base_url, api_key="test", max_retries=max_retries)


def _interpreter(client: AsyncOpenAI, **kwargs: Any) -> VllmInterpreter:
    return VllmInterpreter(client, "model-a", SCHEMA, SYSTEM, **kwargs)


@pytest.mark.asyncio
async def test_success_returns_output_and_raw() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[VALID_JSON]))
        output, raw = await _interpreter(client).interpret(A_INPUT)
    assert raw == VALID_JSON
    assert output.action is Action.NEXT
    assert output.next_item == "q2"
    assert output.values[0].key == "k"


@pytest.mark.asyncio
async def test_request_body() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[VALID_JSON]))
        await _interpreter(client).interpret(A_INPUT)
    (body,) = server.requests
    assert body["model"] == "model-a"
    assert body["messages"] == [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": dump_model_input(A_INPUT)},
    ]
    assert body["max_tokens"] == 800
    assert body["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "a_output", "schema": SCHEMA},
    }
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert set(body) == {
        "model",
        "messages",
        "max_tokens",
        "response_format",
        "chat_template_kwargs",
    }
    for key in (
        "temperature",
        "top_p",
        "top_k",
        "presence_penalty",
        "frequency_penalty",
        "seed",
        "n",
        "stop",
    ):
        assert key not in body


def test_dump_model_input_sorted_and_unescaped() -> None:
    assert dump_model_input({"b": "가", "a": 1}) == '{"a": 1, "b": "가"}'
    dumped = json.loads(dump_model_input(A_INPUT))
    assert list(dumped) == sorted(dumped)


def test_dump_model_input_accepts_any_mapping() -> None:
    assert dump_model_input(MappingProxyType({"b": "가", "a": 1})) == '{"a": 1, "b": "가"}'


@pytest.mark.asyncio
async def test_broken_json_is_format_violation_with_raw() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["not json"]))
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.FORMAT_VIOLATION
    assert info.value.raw == "not json"


@pytest.mark.asyncio
async def test_schema_violation_is_format_violation_with_raw() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=['{"action": "NEXT"}']))
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.FORMAT_VIOLATION
    assert info.value.raw == '{"action": "NEXT"}'


@pytest.mark.asyncio
async def test_empty_content_is_format_violation_without_raw() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[]))
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.FORMAT_VIOLATION
    assert info.value.raw is None


@pytest.mark.asyncio
async def test_length_with_valid_json_is_success() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[VALID_JSON], finish_reason="length"))
        output, raw = await _interpreter(client).interpret(A_INPUT)
    assert raw == VALID_JSON
    assert output.action is Action.NEXT


@pytest.mark.asyncio
async def test_length_with_cut_json_is_format_violation() -> None:
    cut = VALID_JSON[:20]
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[cut], finish_reason="length"))
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.FORMAT_VIOLATION
    assert info.value.raw == cut


@pytest.mark.asyncio
async def test_status_error_is_server_error() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], status=500))
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.SERVER_ERROR
    assert info.value.raw is None


@pytest.mark.asyncio
async def test_no_choices_is_server_error() -> None:
    body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": []}
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], body=body))
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.SERVER_ERROR
    assert info.value.raw is None


@pytest.mark.asyncio
async def test_other_api_error_is_server_error(monkeypatch: pytest.MonkeyPatch) -> None:
    # An openai.APIError that is neither a status nor a connection error, such as
    # APIResponseValidationError. with_options drops strict validation, so the SDK
    # call is replaced to raise it directly.
    error = openai.APIError("scripted", httpx2.Request("POST", "http://test/v1"), body=None)

    async def raise_api_error(*args: object, **kwargs: object) -> NoReturn:
        raise error

    monkeypatch.setattr(AsyncCompletions, "create", raise_api_error)
    async with AsyncOpenAI(base_url="http://127.0.0.1:1/v1", api_key="test") as client:
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.SERVER_ERROR
    assert info.value.__cause__ is error


@pytest.mark.asyncio
async def test_connection_refused_is_no_response() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with AsyncOpenAI(
        base_url=f"http://127.0.0.1:{port}/v1", api_key="test", max_retries=0
    ) as client:
        with pytest.raises(InterpreterError) as info:
            await _interpreter(client).interpret(A_INPUT)
    assert info.value.kind is FailureKind.NO_RESPONSE


@pytest.mark.asyncio
async def test_client_retries_are_disabled() -> None:
    async with FakeOpenAIServer() as server, _client(server, max_retries=2) as client:
        server.queue(FakeReply(chunks=[], status=500), FakeReply(chunks=[VALID_JSON]))
        with pytest.raises(InterpreterError):
            await _interpreter(client).interpret(A_INPUT)
    assert len(server.requests) == 1


@pytest.mark.asyncio
async def test_large_prompt_tokens_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[VALID_JSON], prompt_tokens=4321))
        with caplog.at_level(logging.WARNING, logger="openit.adapters.llm.interpreter"):
            await _interpreter(client).interpret(A_INPUT)
    assert "4321" in caplog.text
    assert "4320" in caplog.text


@pytest.mark.asyncio
async def test_prompt_tokens_at_threshold_is_silent(caplog: pytest.LogCaptureFixture) -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[VALID_JSON], prompt_tokens=4320))
        with caplog.at_level(logging.WARNING, logger="openit.adapters.llm.interpreter"):
            await _interpreter(client).interpret(A_INPUT)
    assert caplog.text == ""
