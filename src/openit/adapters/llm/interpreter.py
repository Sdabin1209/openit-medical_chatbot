"""Interpreter port over vLLM's OpenAI-compatible API with structured output."""

import logging
from collections.abc import Mapping
from typing import Any

import openai
from openai import AsyncOpenAI
from pydantic import ValidationError

from openit.adapters.llm.serialization import dump_model_input
from openit.domain.ports import InterpreterError
from openit.domain.types import AInput, AOutput, FailureKind

_LOGGER = logging.getLogger(__name__)
_TIMEOUT = openai.Timeout(60.0, connect=5.0)


class VllmInterpreter:
    def __init__(
        self,
        client: AsyncOpenAI,
        model: str,
        schema: Mapping[str, Any],
        system_prompt: str,
        max_tokens: int = 800,
        prompt_token_warning: int = 4320,
    ) -> None:
        self._client = client.with_options(max_retries=0, timeout=_TIMEOUT)
        self._model = model
        self._schema = dict(schema)
        self._system_prompt = system_prompt
        self._max_tokens = max_tokens
        self._prompt_token_warning = prompt_token_warning

    async def interpret(self, a_input: AInput) -> tuple[AOutput, str]:
        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": self._system_prompt},
                    {"role": "user", "content": dump_model_input(a_input)},
                ],
                max_tokens=self._max_tokens,
                response_format={
                    "type": "json_schema",
                    "json_schema": {"name": "a_output", "schema": self._schema},
                },
                extra_body={"chat_template_kwargs": {"enable_thinking": False}},
            )
        except openai.APIConnectionError as error:
            raise InterpreterError(FailureKind.NO_RESPONSE) from error
        except openai.APIStatusError as error:
            raise InterpreterError(FailureKind.SERVER_ERROR) from error

        usage = response.usage
        if usage is not None and usage.prompt_tokens > self._prompt_token_warning:
            _LOGGER.warning(
                "interpreter prompt has %d tokens, above the %d warning threshold",
                usage.prompt_tokens,
                self._prompt_token_warning,
            )
        raw = response.choices[0].message.content
        if not raw:
            raise InterpreterError(FailureKind.FORMAT_VIOLATION)
        try:
            return AOutput.model_validate_json(raw), raw
        except ValidationError as error:
            raise InterpreterError(FailureKind.FORMAT_VIOLATION, raw) from error
