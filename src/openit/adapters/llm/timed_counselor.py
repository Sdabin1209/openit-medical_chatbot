"""Counselor wrapper that ends a stream not finished in time after its first content chunk.

The time before the first chunk is not measured here; that budget belongs to the
application; the composition root (interfaces) wraps this around the adapter
(design 11.4 as changed by phase 4 design 15.11, Q73).
"""

import asyncio
from collections.abc import AsyncGenerator, Mapping

from openit.domain.ports import Counselor, CounselorError
from openit.domain.types import FailureKind


class TimedCounselor:
    def __init__(self, inner: Counselor, after_first_token_seconds: float = 30.0) -> None:
        self._inner = inner
        self._after_first_token_seconds = after_first_token_seconds

    async def stream(self, b_input: Mapping[str, object]) -> AsyncGenerator[str, None]:
        """The inner stream's chunks, unchanged. Once a non-empty chunk has arrived, the
        rest of the stream must end within the limit, or the inner stream is closed and
        TIMEOUT_AFTER_FIRST_TOKEN is raised. Empty chunks do not start the clock. A
        TimeoutError raised by the inner stream itself propagates unchanged."""
        chunks = self._inner.stream(b_input)
        deadline: float | None = None
        try:
            while True:
                scope = asyncio.timeout_at(deadline)
                try:
                    async with scope:
                        chunk = await anext(chunks)
                except StopAsyncIteration:
                    return
                except TimeoutError as error:
                    # Only this wrapper's own deadline is relabelled; a TimeoutError the
                    # inner stream raises itself passes through unchanged.
                    if not scope.expired():
                        raise
                    raise CounselorError(FailureKind.TIMEOUT_AFTER_FIRST_TOKEN) from error
                if chunk and deadline is None:
                    loop = asyncio.get_running_loop()
                    deadline = loop.time() + self._after_first_token_seconds
                yield chunk
        finally:
            close = getattr(chunks, "aclose", None)
            if close is not None:
                await close()
