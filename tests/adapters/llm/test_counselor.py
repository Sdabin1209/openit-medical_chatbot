import logging
import socket
from types import MappingProxyType
from typing import Any

import pytest
from openai import AsyncOpenAI

from openit.adapters.llm.counselor import VllmCounselor
from openit.adapters.llm.serialization import dump_model_input
from openit.domain.ports import CounselorError
from openit.domain.types import FailureKind
from tests.support.fake_openai import FakeOpenAIServer, FakeReply

SYSTEM = "counselor system prompt"
B_INPUT: MappingProxyType[str, object] = MappingProxyType(
    {"action": "NEXT", "question": "next question", "known": "a value"}
)


def _client(server: FakeOpenAIServer, max_retries: int = 0) -> AsyncOpenAI:
    return AsyncOpenAI(base_url=server.base_url, api_key="test", max_retries=max_retries)


def _counselor(client: AsyncOpenAI, **kwargs: Any) -> VllmCounselor:
    return VllmCounselor(client, "model-b", SYSTEM, **kwargs)


async def _collect(counselor: VllmCounselor, chunks: list[str]) -> None:
    async for chunk in counselor.stream(B_INPUT):
        chunks.append(chunk)


@pytest.mark.asyncio
async def test_streams_content_chunks_in_order() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["one ", "two ", "three"]))
        await _collect(_counselor(client), chunks)
    assert chunks == ["one ", "two ", "three"]


@pytest.mark.asyncio
async def test_empty_content_chunks_are_not_yielded() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["one", "", "two"]))
        await _collect(_counselor(client), chunks)
    assert chunks == ["one", "two"]


@pytest.mark.asyncio
async def test_request_body() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["hi"]))
        await _collect(_counselor(client), [])
    (body,) = server.requests
    assert set(body) == {
        "model",
        "messages",
        "max_tokens",
        "stream",
        "stream_options",
        "chat_template_kwargs",
    }
    assert body["model"] == "model-b"
    assert body["messages"] == [
        {"role": "system", "content": SYSTEM},
        {"role": "user", "content": dump_model_input(B_INPUT)},
    ]
    assert body["max_tokens"] == 152
    assert body["stream"] is True
    assert body["stream_options"] == {"include_usage": True}
    assert body["chat_template_kwargs"] == {"enable_thinking": False}


@pytest.mark.asyncio
async def test_length_is_truncated() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["cut ", "off"], finish_reason="length"))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), chunks)
    assert info.value.kind is FailureKind.TRUNCATED
    assert chunks == ["cut ", "off"]


@pytest.mark.asyncio
async def test_abort_is_server_error_after_the_content() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["partial ", "reply"], finish_reason="abort"))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), chunks)
    assert info.value.kind is FailureKind.SERVER_ERROR
    assert chunks == ["partial ", "reply"]


@pytest.mark.asyncio
async def test_abort_without_content_is_server_error() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], finish_reason="abort"))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), [])
    assert info.value.kind is FailureKind.SERVER_ERROR


@pytest.mark.asyncio
async def test_status_error_is_server_error() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], status=500))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), [])
    assert info.value.kind is FailureKind.SERVER_ERROR


@pytest.mark.asyncio
async def test_refused_before_first_token_is_no_response() -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    async with AsyncOpenAI(
        base_url=f"http://127.0.0.1:{port}/v1", api_key="test", max_retries=0
    ) as client:
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), [])
    assert info.value.kind is FailureKind.NO_RESPONSE


@pytest.mark.asyncio
async def test_disconnect_before_first_content_is_no_response() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["never"], fail_after_chunks=0))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), chunks)
    assert info.value.kind is FailureKind.NO_RESPONSE
    assert chunks == []


@pytest.mark.asyncio
async def test_disconnect_after_first_token_is_server_error() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["one", "two", "three"], fail_after_chunks=1))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), chunks)
    assert info.value.kind is FailureKind.SERVER_ERROR
    assert chunks == ["one"]


@pytest.mark.asyncio
async def test_error_frame_mid_stream_is_server_error() -> None:
    chunks: list[str] = []
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["one", "two", "three"], error_after_chunks=1))
        with pytest.raises(CounselorError) as info:
            await _collect(_counselor(client), chunks)
    assert info.value.kind is FailureKind.SERVER_ERROR
    assert chunks == ["one"]


@pytest.mark.asyncio
async def test_client_retries_are_disabled() -> None:
    async with FakeOpenAIServer() as server, _client(server, max_retries=2) as client:
        server.queue(FakeReply(chunks=[], status=500), FakeReply(chunks=["hi"]))
        with pytest.raises(CounselorError):
            await _collect(_counselor(client), [])
    assert len(server.requests) == 1


@pytest.mark.asyncio
async def test_large_prompt_tokens_logs_warning(caplog: pytest.LogCaptureFixture) -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["hi"], prompt_tokens=3945))
        with caplog.at_level(logging.WARNING, logger="openit.adapters.llm.counselor"):
            await _collect(_counselor(client), [])
    assert "3945" in caplog.text
    assert "3944" in caplog.text


@pytest.mark.asyncio
async def test_prompt_tokens_at_threshold_is_silent(caplog: pytest.LogCaptureFixture) -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["hi"], prompt_tokens=3944))
        with caplog.at_level(logging.WARNING, logger="openit.adapters.llm.counselor"):
            await _collect(_counselor(client), [])
    assert caplog.text == ""
