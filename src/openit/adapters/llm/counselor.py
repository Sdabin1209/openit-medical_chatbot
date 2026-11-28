"""Counselor port over vLLM's OpenAI-compatible API, streamed."""

import logging
from collections.abc import AsyncGenerator, Mapping

import openai
from openai import AsyncOpenAI

from openit.adapters.llm.client_policy import apply_client_policy
from openit.adapters.llm.serialization import dump_model_input
from openit.domain.ports import CounselorError
from openit.domain.types import FailureKind

_LOGGER = logging.getLogger(__name__)


class VllmCounselor:
    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        system_prompt: str,
        max_tokens: int = 152,
        prompt_token_warning: int = 3944,
    ) -> None:
        self._client = apply_client_policy(client)
        self._model = model
        self._system_prompt = system_prompt
        self._max_tokens = max_tokens
        self._prompt_token_warning = prompt_token_warning

    async def stream(self, b_input: Mapping[str, object]) -> AsyncGenerator[str, None]:
        """B's non-empty content chunks in order. A connection error before the first
        of them is NO_RESPONSE; any later failure, and any status error, is SERVER_ERROR.
        After all chunks, finish_reason "length" (cut by the token cap) raises TRUNCATED,
        and any other value but "stop" (e.g. vLLM's "abort") raises SERVER_ERROR."""
        got_content = False
        finish_reason: str | None = None
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": self._system_prompt},
                    {"role": "user", "content": dump_model_input(b_input)},
                ],
                max_tokens=self._max_tokens,
                stream=True,
                stream_options={"include_usage": True},
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
            async with response:
                async for chunk in response:
                    if chunk.usage is not None:
                        self._warn_on_large_prompt(chunk.usage.prompt_tokens)
                    for choice in chunk.choices:
                        if choice.delta.content:
                            got_content = True
                            yield choice.delta.content
                        if choice.finish_reason is not None:
                            finish_reason = choice.finish_reason
        except openai.APIConnectionError as error:
            kind = FailureKind.SERVER_ERROR if got_content else FailureKind.NO_RESPONSE
            raise CounselorError(kind) from error
        except openai.APIError as error:
            # Status errors, in-stream error frames and every other SDK error.
            raise CounselorError(FailureKind.SERVER_ERROR) from error
        if finish_reason == "length":
            raise CounselorError(FailureKind.TRUNCATED)
        if finish_reason not in (None, "stop"):
            # The server ended the reply itself (vLLM's "abort"); it is not B's answer.
            raise CounselorError(FailureKind.SERVER_ERROR)

    def _warn_on_large_prompt(self, prompt_tokens: int) -> None:
        if prompt_tokens > self._prompt_token_warning:
            _LOGGER.warning(
                "counselor prompt has %d tokens, above the %d warning threshold",
                prompt_tokens,
                self._prompt_token_warning,
            )
