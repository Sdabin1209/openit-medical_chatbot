"""The real-model test has an overall time limit, so a hung server fails the run."""

import asyncio

import pytest

from tests.e2e import test_real_vllm


def test_the_limit_defaults_to_180_seconds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENIT_E2E_TIMEOUT_SECONDS", raising=False)
    assert test_real_vllm.e2e_timeout_seconds() == 180.0


def test_the_limit_is_read_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENIT_E2E_TIMEOUT_SECONDS", "7.5")
    assert test_real_vllm.e2e_timeout_seconds() == 7.5


@pytest.mark.asyncio
async def test_a_body_over_the_limit_fails_naming_the_limit() -> None:
    async def hangs() -> None:
        await asyncio.sleep(10)

    with pytest.raises(pytest.fail.Exception, match=r"0\.05 seconds"):
        await test_real_vllm.run_within_limit(hangs(), 0.05)


@pytest.mark.asyncio
async def test_a_body_within_the_limit_passes() -> None:
    async def quick() -> None:
        await asyncio.sleep(0)

    await test_real_vllm.run_within_limit(quick(), 5)
