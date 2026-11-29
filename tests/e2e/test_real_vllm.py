"""The engine over the real models A and B served by vLLM (spec §9, `e2e`).

Runs only on the GPU server the user opens: it skips unless both OPENIT_VLLM_A_URL and
OPENIT_VLLM_B_URL are set to OpenAI-compatible base URLs ending in /v1; it sends
OPENIT_VLLM_API_KEY to both. The whole test is limited to
OPENIT_E2E_TIMEOUT_SECONDS (default 180; a value that is not a positive, finite number of
seconds fails the test before it calls a model). Model replies
vary, so it never asserts their content: only that A's output parsed and B replied.
"""

import asyncio
import math
import os
from collections.abc import Coroutine
from pathlib import Path

import pytest
from openai import AsyncOpenAI

from openit.adapters.llm.a_schema import build_a_schema
from openit.adapters.llm.counselor import VllmCounselor
from openit.adapters.llm.interpreter import VllmInterpreter
from openit.adapters.llm.prompts import load_system_prompts
from openit.adapters.questionnaire import (
    DataPhraseBook,
    load_questionnaire,
    read_questionnaire_dir,
)
from openit.domain.ports import Ports
from openit.domain.turn_graph import run_turn
from openit.domain.types import FailureKind, SessionState, TurnResult

ROOT = Path(__file__).resolve().parents[2]
QUESTIONNAIRE_DIR = ROOT / "questionnaires" / "national-health-screening"
PROMPTS_DIR = ROOT / "model-prompts" / "national-health-screening-1118"
A_URL = os.environ.get("OPENIT_VLLM_A_URL", "")
B_URL = os.environ.get("OPENIT_VLLM_B_URL", "")
# The served model names from spec §8.
A_MODEL = os.environ.get("OPENIT_VLLM_A_MODEL", "openit-a")
B_MODEL = os.environ.get("OPENIT_VLLM_B_MODEL", "openit-b")
# The key the servers require (compose.yaml: OPENIT_VLLM_API_KEY).
API_KEY = os.environ.get("OPENIT_VLLM_API_KEY", "EMPTY")
TIMEOUT_ENV = "OPENIT_E2E_TIMEOUT_SECONDS"
DEFAULT_TIMEOUT_SECONDS = 180.0
UTTERANCE = "아니요, 그런 진단은 받은 적 없어요."


def e2e_timeout_seconds() -> float:
    """The overall limit for the test, from OPENIT_E2E_TIMEOUT_SECONDS (default 180).

    Empty, not a number, nan, inf or not above zero fails the test naming the variable."""
    raw = os.environ.get(TIMEOUT_ENV)
    if raw is None:
        return DEFAULT_TIMEOUT_SECONDS
    try:
        seconds = float(raw)
    except ValueError:
        seconds = math.nan
    if not (math.isfinite(seconds) and seconds > 0):
        pytest.fail(f"{TIMEOUT_ENV} must be a positive number of seconds, got {raw!r}")
    return seconds


async def run_within_limit(body: Coroutine[None, None, None], seconds: float) -> None:
    """Run the body; fail the test naming the limit if it takes longer (a hung server).

    Only the expiry of this limit is reported so; a TimeoutError raised inside the body
    (a client's own timeout) goes through as itself."""
    limit = asyncio.timeout(seconds)
    try:
        async with limit:
            await body
    except TimeoutError:
        if not limit.expired():
            raise
        pytest.fail(f"the real-model test exceeded its overall limit of {seconds} seconds")


def _replied(result: TurnResult) -> None:
    """A's output parsed (no format violation) and B's reply is not empty."""
    failure = result.failure
    assert failure is None or failure.kind is not FailureKind.FORMAT_VIOLATION
    assert result.reply, f"no reply from B; the turn failed with {failure}"


@pytest.mark.e2e
@pytest.mark.skipif(
    not (A_URL and B_URL), reason="OPENIT_VLLM_A_URL and OPENIT_VLLM_B_URL are not both set"
)
@pytest.mark.asyncio
async def test_real_models_first_and_second_turn() -> None:
    seconds = e2e_timeout_seconds()  # Before the body exists, so a refusal leaves none.
    await run_within_limit(_first_and_second_turn(), seconds)


async def _first_and_second_turn() -> None:
    loaded = load_questionnaire(read_questionnaire_dir(QUESTIONNAIRE_DIR))
    questionnaire = loaded.questionnaire
    prompts = load_system_prompts(PROMPTS_DIR)
    async with (
        AsyncOpenAI(base_url=A_URL, api_key=API_KEY) as a_client,
        AsyncOpenAI(base_url=B_URL, api_key=API_KEY) as b_client,
    ):
        ports = Ports(
            interpreter=VllmInterpreter(
                a_client, A_MODEL, build_a_schema(questionnaire), prompts.interpreter
            ),
            counselor=VllmCounselor(b_client, B_MODEL, prompts.counselor),
            phrase_book=DataPhraseBook(loaded),
            questionnaire=questionnaire,
        )
        start = SessionState(
            questionnaire_url=questionnaire.url, questionnaire_version=questionnaire.version
        )
        first = await run_turn(start, None, ports)
        _replied(first)
        second = await run_turn(first.state, UTTERANCE, ports)
        _replied(second)
    assert second.record is not None
    assert second.record.a_output_raw
