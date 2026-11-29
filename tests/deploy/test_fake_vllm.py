"""The bundle tests' stand-in for vLLM, against the app's own model adapters."""

import asyncio
import contextlib
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
import uvicorn
from openai import AsyncOpenAI

from openit.adapters.llm.a_schema import build_a_schema
from openit.adapters.llm.counselor import VllmCounselor
from openit.adapters.llm.interpreter import VllmInterpreter
from openit.domain.ports import CounselorError, InterpreterError
from openit.domain.types import Action, AInput
from tests.deploy.fake_vllm import make_app
from tests.domain.turn.fakes import load_national

pytestmark = pytest.mark.asyncio

KEY = "test-model-key"
QUESTIONNAIRE = load_national().questionnaire
A_INPUT = AInput(question_id="Q1.D01", current_question="?", user_utterance="no", state={})


@asynccontextmanager
async def _served(model: str) -> AsyncIterator[str]:
    """The fake on a free local port; its base URL."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    app = make_app(model, KEY, chunk_delay=0.0)
    server = uvicorn.Server(uvicorn.Config(app, log_level="critical", lifespan="off"))
    task = asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            assert not task.done()
            await asyncio.sleep(0.005)
        yield f"http://127.0.0.1:{sock.getsockname()[1]}"
    finally:
        server.should_exit = True
        with contextlib.suppress(asyncio.CancelledError):
            await task


def _interpreter(client: AsyncOpenAI, model: str = "openit-a") -> VllmInterpreter:
    return VllmInterpreter(client, model, build_a_schema(QUESTIONNAIRE), "system")


async def test_a_answers_the_current_item_with_a_valid_action() -> None:
    async with _served("openit-a") as base, AsyncOpenAI(base_url=f"{base}/v1", api_key=KEY) as c:
        output, _ = await _interpreter(c).interpret(A_INPUT)

    assert output.action is Action.NEXT
    fields = QUESTIONNAIRE.item("Q1.D01").fields
    assert {(v.key, v.value, v.save) for v in output.values} == {
        (field.key, False, True) for field in fields
    }


async def test_b_streams_a_reply_in_several_pieces() -> None:
    async with _served("openit-b") as base, AsyncOpenAI(base_url=f"{base}/v1", api_key=KEY) as c:
        chunks = [chunk async for chunk in VllmCounselor(c, "openit-b", "system").stream({})]

    assert len(chunks) > 2 and "".join(chunks).strip()


async def test_the_key_and_the_served_name_are_checked() -> None:
    async with _served("openit-a") as base:
        async with httpx.AsyncClient(base_url=base) as http:
            assert (await http.get("/health")).status_code == 200
            assert (await http.get("/v1/models")).status_code == 401
            listed = await http.get("/v1/models", headers={"Authorization": f"Bearer {KEY}"})
            assert [model["id"] for model in listed.json()["data"]] == ["openit-a"]
        async with AsyncOpenAI(base_url=f"{base}/v1", api_key="wrong", max_retries=0) as wrong:
            with pytest.raises(InterpreterError):
                await _interpreter(wrong).interpret(A_INPUT)
        async with AsyncOpenAI(base_url=f"{base}/v1", api_key=KEY, max_retries=0) as c:
            with pytest.raises(InterpreterError):
                await _interpreter(c, "openit-b").interpret(A_INPUT)
            with pytest.raises(CounselorError):
                async for _ in VllmCounselor(c, "openit-b", "system").stream({}):
                    pass
