import time

import openai
import pytest
from openai import AsyncOpenAI
from openai.types.chat import ChatCompletionUserMessageParam

from tests.support.fake_openai import FakeOpenAIServer, FakeReply

MESSAGES: list[ChatCompletionUserMessageParam] = [{"role": "user", "content": "hi"}]


def _client(server: FakeOpenAIServer) -> AsyncOpenAI:
    return AsyncOpenAI(base_url=server.base_url, api_key="test", max_retries=0)


@pytest.mark.asyncio
async def test_non_stream_reply() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["he", "llo"], finish_reason="length", prompt_tokens=7))
        resp = await client.chat.completions.create(model="m", messages=MESSAGES)
    assert resp.choices[0].message.content == "hello"
    assert resp.choices[0].finish_reason == "length"
    assert resp.usage is not None
    assert resp.usage.prompt_tokens == 7
    assert resp.usage.completion_tokens == 2
    assert resp.usage.total_tokens == 9


@pytest.mark.asyncio
async def test_stream_chunks_arrive_with_delay() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["a", "b", "c"], chunk_delay=0.15))
        stream = await client.chat.completions.create(
            model="m",
            messages=MESSAGES,
            stream=True,
            stream_options={"include_usage": True},
        )
        arrivals: list[float] = []
        texts: list[str] = []
        roles: list[str | None] = []
        finish: list[str | None] = []
        usage = None
        async for chunk in stream:
            if chunk.usage is not None:
                usage = chunk.usage
            if not chunk.choices:
                continue
            delta = chunk.choices[0].delta
            roles.append(delta.role)
            finish.append(chunk.choices[0].finish_reason)
            if delta.content:
                texts.append(delta.content)
                arrivals.append(time.monotonic())
    assert texts == ["a", "b", "c"]
    assert roles[0] == "assistant"
    assert finish[-1] == "stop"
    assert all(f is None for f in finish[:-1])
    assert usage is not None
    assert usage.prompt_tokens == 10
    assert usage.completion_tokens == 3
    assert arrivals[1] - arrivals[0] >= 0.1
    assert arrivals[2] - arrivals[1] >= 0.1


@pytest.mark.asyncio
async def test_stream_without_include_usage_has_no_usage() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["a"]))
        stream = await client.chat.completions.create(model="m", messages=MESSAGES, stream=True)
        usages = [c.usage async for c in stream]
    assert all(u is None for u in usages)


@pytest.mark.asyncio
async def test_status_error() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], status=500))
        with pytest.raises(openai.InternalServerError) as info:
            await client.chat.completions.create(model="m", messages=MESSAGES)
    assert info.value.status_code == 500


@pytest.mark.asyncio
async def test_empty_queue_answers_500_with_clear_body() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        with pytest.raises(openai.InternalServerError) as info:
            await client.chat.completions.create(model="m", messages=MESSAGES)
    assert "no queued reply" in str(info.value)


@pytest.mark.asyncio
async def test_disconnect_mid_stream() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["a", "b", "c"], fail_after_chunks=1))
        stream = await client.chat.completions.create(model="m", messages=MESSAGES, stream=True)
        texts: list[str] = []
        with pytest.raises(openai.APIError) as info:
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    texts.append(chunk.choices[0].delta.content)
    assert texts == ["a"]
    assert type(info.value) is openai.APIConnectionError


@pytest.mark.asyncio
async def test_records_request_bodies() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["x"]), FakeReply(chunks=["y"]))
        await client.chat.completions.create(
            model="m",
            messages=MESSAGES,
            max_tokens=5,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}},
        )
        await client.chat.completions.create(model="m2", messages=MESSAGES)
    assert len(server.requests) == 2
    assert server.requests[0]["max_tokens"] == 5
    assert server.requests[0]["chat_template_kwargs"] == {"enable_thinking": False}
    assert server.requests[0]["messages"] == MESSAGES
    assert server.requests[1]["model"] == "m2"


@pytest.mark.asyncio
async def test_health() -> None:
    import httpx

    async with FakeOpenAIServer() as server:
        root = server.base_url.removesuffix("/v1")
        async with httpx.AsyncClient() as http:
            resp = await http.get(f"{root}/health")
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_error_frame_mid_stream() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["a", "b", "c"], error_after_chunks=2))
        stream = await client.chat.completions.create(model="m", messages=MESSAGES, stream=True)
        texts: list[str] = []
        with pytest.raises(openai.APIError) as info:
            async for chunk in stream:
                if chunk.choices and chunk.choices[0].delta.content:
                    texts.append(chunk.choices[0].delta.content)
    assert texts == ["a", "b"]
    assert type(info.value) is openai.APIError
    assert not isinstance(info.value, openai.APIConnectionError | openai.APIStatusError)


@pytest.mark.asyncio
async def test_non_stream_body_override() -> None:
    body = {"id": "x", "object": "chat.completion", "created": 0, "model": "m", "choices": []}
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], body=body))
        resp = await client.chat.completions.create(model="m", messages=MESSAGES)
    assert resp.choices == []


@pytest.mark.asyncio
async def test_non_stream_first_delay() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=["x"], first_delay=0.2))
        started = time.monotonic()
        await client.chat.completions.create(model="m", messages=MESSAGES)
        elapsed = time.monotonic() - started
    assert elapsed >= 0.15


@pytest.mark.asyncio
async def test_status_error_first_delay() -> None:
    async with FakeOpenAIServer() as server, _client(server) as client:
        server.queue(FakeReply(chunks=[], status=500, first_delay=0.2))
        started = time.monotonic()
        with pytest.raises(openai.InternalServerError):
            await client.chat.completions.create(model="m", messages=MESSAGES)
        elapsed = time.monotonic() - started
    assert elapsed >= 0.15
