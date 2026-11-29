"""A stand-in for one vLLM server, for the bundle tests (phase 7 part 2 design §12).

It is the part of vLLM's OpenAI-compatible API the app uses: `/health` without a key,
`/v1/models` and `/v1/chat/completions` behind `--api-key` (here `VLLM_API_KEY`), one
served model name. A request with `response_format` (model A) gets an action that answers
the asked item's fields, read from the request's own schema; a streaming request without
one (model B) gets a fixed reply in several pieces.

The test override runs this file in the app image, so it may import only what that image
has (Starlette and uvicorn).
"""

import argparse
import asyncio
import json
import os
import time
from collections.abc import AsyncIterator, Sequence
from typing import Any

import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

REPLY_PIECES = ("This ", "is ", "the ", "stand-in ", "counselor.")


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse(
        {"error": {"message": message, "type": "fake_error", "param": None, "code": status}},
        status_code=status,
    )


def _answer_for(schema: dict[str, Any]) -> Any:
    if "enum" in schema:
        return schema["enum"][0]
    return {"boolean": False, "integer": 1, "number": 1.0}[schema["type"]]


def _action(body: dict[str, Any]) -> str:
    """A NEXT that saves a value for every field of the asked item; HOLD if it has none."""
    asked = json.loads(body["messages"][-1]["content"])["question_id"]
    schema = body["response_format"]["json_schema"]["schema"]
    values = []
    for branch in schema["properties"]["values"]["items"]["anyOf"]:
        key = branch["properties"]["key"]["const"]
        if key.startswith(f"{asked}."):
            values.append(
                {
                    "key": key,
                    "precision": "exact",
                    "save": True,
                    "status": "ANSWERED",
                    "value": _answer_for(branch["properties"]["value"]["anyOf"][0]),
                }
            )
    return json.dumps(
        {
            "action": "NEXT" if values else "HOLD",
            "next_item": "END",
            "targets": [],
            "values": values,
        }
    )


def _reply(model: str, kind: str, choices: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return {
        "id": "chatcmpl-fake",
        "object": kind,
        "created": int(time.time()),
        "model": model,
        "choices": choices,
        **extra,
    }


_USAGE = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}


async def _stream(model: str, include_usage: bool, chunk_delay: float) -> AsyncIterator[bytes]:
    def frame(choices: list[dict[str, Any]], **extra: Any) -> bytes:
        chunk = _reply(model, "chat.completion.chunk", choices, **extra)
        return f"data: {json.dumps(chunk)}\n\n".encode()

    for index, piece in enumerate(REPLY_PIECES):
        if index:
            await asyncio.sleep(chunk_delay)
        finish = "stop" if index == len(REPLY_PIECES) - 1 else None
        yield frame([{"index": 0, "delta": {"content": piece}, "finish_reason": finish}])
    if include_usage:
        yield frame([], usage=_USAGE)
    yield b"data: [DONE]\n\n"


def make_app(model: str, api_key: str, *, chunk_delay: float = 0.2) -> Starlette:
    """The server of the served model `model`, which wants `api_key` under `/v1`."""

    def refused(request: Request) -> Response | None:
        if request.headers.get("Authorization") != f"Bearer {api_key}":
            return _error(401, "invalid api key")
        return None

    async def health(request: Request) -> Response:
        return Response("")

    async def models(request: Request) -> Response:
        return refused(request) or JSONResponse(
            {"object": "list", "data": [{"id": model, "object": "model", "owned_by": "fake"}]}
        )

    async def completions(request: Request) -> Response:
        if (refusal := refused(request)) is not None:
            return refusal
        body = await request.json()
        if body.get("model") != model:
            return _error(404, "no such model")
        if body.get("chat_template_kwargs") != {"enable_thinking": False}:
            return _error(400, "the models are called with enable_thinking=false")
        if "response_format" in body:
            message = {"role": "assistant", "content": _action(body)}
            choice = {"index": 0, "message": message, "finish_reason": "stop"}
            return JSONResponse(_reply(model, "chat.completion", [choice], usage=_USAGE))
        if not body.get("stream"):
            return _error(400, "neither a structured nor a streaming request")
        include_usage = bool((body.get("stream_options") or {}).get("include_usage"))
        return StreamingResponse(
            _stream(model, include_usage, chunk_delay), media_type="text/event-stream"
        )

    return Starlette(
        routes=[
            Route("/health", health),
            Route("/v1/models", models),
            Route("/v1/chat/completions", completions, methods=["POST"]),
        ]
    )


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="A stand-in for one vLLM server.")
    parser.add_argument("--served-model-name", required=True)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    app = make_app(args.served_model_name, os.environ["VLLM_API_KEY"])
    uvicorn.run(app, host="0.0.0.0", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
