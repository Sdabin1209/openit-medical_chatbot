import openai
import pytest
from openai import AsyncOpenAI

from openit.adapters.llm.client_policy import apply_client_policy


@pytest.mark.asyncio
async def test_policy_disables_retries_and_sets_sixty_read_five_connect() -> None:
    async with AsyncOpenAI(
        base_url="http://127.0.0.1:1/v1", api_key="test", max_retries=5, timeout=1.0
    ) as client:
        policed = apply_client_policy(client)
    assert policed.max_retries == 0
    assert isinstance(policed.timeout, openai.Timeout)
    assert policed.timeout.read == 60.0
    assert policed.timeout.connect == 5.0
