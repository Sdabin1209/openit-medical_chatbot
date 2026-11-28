"""The one SDK call policy both model adapters apply to the client they are given.

The SDK never retries, so every retry is the domain's (phase 3 design 11.8). Reads time
out after 60 s and connects after 5 s (phase 3 Task 5 ruling).
"""

import openai
from openai import AsyncOpenAI

_TIMEOUT = openai.Timeout(60.0, connect=5.0)


def apply_client_policy(client: AsyncOpenAI) -> AsyncOpenAI:
    """A copy of `client` with retries off and the 60 s read / 5 s connect timeout."""
    return client.with_options(max_retries=0, timeout=_TIMEOUT)
