import asyncio
import time
from collections.abc import AsyncIterator, Mapping, Sequence

import pytest

from openit.adapters.llm.timed_counselor import TimedCounselor
from openit.domain.ports import CounselorError
from openit.domain.types import FailureKind

B_INPUT: Mapping[str, object] = {"action": "NEXT"}
LIMIT = 0.05


class ScriptedCounselor:
    """Yields each (delay, chunk) step after sleeping `delay`; records that it was closed."""

    def __init__(self, steps: Sequence[tuple[float, str]], error: CounselorError | None = None):
        self._steps = steps
        self._error = error
        self.closed = False
        self.inputs: list[Mapping[str, object]] = []

    async def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        self.inputs.append(b_input)
        try:
            for delay, chunk in self._steps:
                await asyncio.sleep(delay)
                yield chunk
            if self._error is not None:
                raise self._error
        finally:
            self.closed = True


async def _collect(counselor: TimedCounselor, chunks: list[str]) -> None:
    async for chunk in counselor.stream(B_INPUT):
        chunks.append(chunk)


@pytest.mark.asyncio
async def test_passes_chunks_through_in_order() -> None:
    inner = ScriptedCounselor([(0.0, "one"), (0.0, "two")])
    chunks: list[str] = []
    await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert chunks == ["one", "two"]
    assert inner.inputs == [B_INPUT]


@pytest.mark.asyncio
async def test_timeout_after_first_token() -> None:
    inner = ScriptedCounselor([(0.0, "one"), (LIMIT * 10, "late")])
    chunks: list[str] = []
    started = time.monotonic()
    with pytest.raises(CounselorError) as info:
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert time.monotonic() - started >= LIMIT
    assert info.value.kind is FailureKind.TIMEOUT_AFTER_FIRST_TOKEN
    assert isinstance(info.value.__cause__, TimeoutError)
    assert chunks == ["one"]


@pytest.mark.asyncio
async def test_deadline_covers_the_whole_stream_after_first_token() -> None:
    # Each gap is shorter than the limit, but together they pass it.
    gap = LIMIT * 0.4
    inner = ScriptedCounselor([(0.0, "a"), (gap, "b"), (gap, "c"), (gap, "d"), (gap, "e")])
    chunks: list[str] = []
    with pytest.raises(CounselorError) as info:
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert info.value.kind is FailureKind.TIMEOUT_AFTER_FIRST_TOKEN
    assert chunks[0] == "a"
    assert "e" not in chunks


@pytest.mark.asyncio
async def test_slow_first_token_is_not_timed() -> None:
    inner = ScriptedCounselor([(LIMIT * 4, "one"), (0.0, "two")])
    chunks: list[str] = []
    await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert chunks == ["one", "two"]


@pytest.mark.asyncio
async def test_empty_role_chunk_is_not_first_token() -> None:
    inner = ScriptedCounselor([(0.0, ""), (LIMIT * 4, "one"), (0.0, "two")])
    chunks: list[str] = []
    await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert [chunk for chunk in chunks if chunk] == ["one", "two"]


@pytest.mark.asyncio
async def test_inner_stream_closed_on_timeout() -> None:
    inner = ScriptedCounselor([(0.0, "one"), (LIMIT * 10, "late")])
    with pytest.raises(CounselorError):
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), [])
    assert inner.closed


@pytest.mark.asyncio
async def test_inner_stream_closed_when_consumer_stops_early() -> None:
    inner = ScriptedCounselor([(0.0, "one"), (0.0, "two"), (0.0, "three")])
    stream = TimedCounselor(inner, after_first_token_seconds=LIMIT).stream(B_INPUT)
    assert await anext(stream) == "one"
    await stream.aclose()
    assert inner.closed


@pytest.mark.asyncio
async def test_inner_stream_closed_when_consumer_is_cancelled() -> None:
    inner = ScriptedCounselor([(0.0, "one"), (LIMIT * 100, "late")])
    task = asyncio.create_task(
        _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT * 1000), [])
    )
    await asyncio.sleep(LIMIT)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert inner.closed


@pytest.mark.asyncio
async def test_inner_counselor_error_propagates_unchanged() -> None:
    error = CounselorError(FailureKind.TRUNCATED)
    inner = ScriptedCounselor([(0.0, "one")], error=error)
    chunks: list[str] = []
    with pytest.raises(CounselorError) as info:
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert info.value is error
    assert chunks == ["one"]


class RaisingCounselor:
    """Yields `chunks`, then raises `error` from inside the inner stream."""

    def __init__(self, chunks: Sequence[str], error: BaseException) -> None:
        self._chunks = chunks
        self._error = error

    async def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        for chunk in self._chunks:
            yield chunk
        raise self._error


@pytest.mark.asyncio
async def test_inner_timeout_error_before_first_token_is_not_relabelled() -> None:
    error = TimeoutError("inner")
    inner = RaisingCounselor([], error)
    with pytest.raises(TimeoutError) as info:
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), [])
    assert info.value is error


@pytest.mark.asyncio
async def test_inner_timeout_error_after_first_token_is_not_relabelled() -> None:
    error = TimeoutError("inner")
    inner = RaisingCounselor(["one"], error)
    chunks: list[str] = []
    with pytest.raises(TimeoutError) as info:
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT * 100), chunks)
    assert info.value is error
    assert chunks == ["one"]


class NonGeneratorStream:
    """An async iterator that is not a generator but has aclose."""

    def __init__(self) -> None:
        self.closed = False

    def __aiter__(self) -> "NonGeneratorStream":
        return self

    async def __anext__(self) -> str:
        if not self.closed and not hasattr(self, "sent"):
            self.sent = True
            return "one"
        await asyncio.sleep(LIMIT * 10)
        return "late"

    async def aclose(self) -> None:
        self.closed = True


class NonGeneratorCounselor:
    def __init__(self) -> None:
        self.stream_obj = NonGeneratorStream()

    def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        return self.stream_obj


@pytest.mark.asyncio
async def test_closes_non_generator_inner_iterator_on_timeout() -> None:
    inner = NonGeneratorCounselor()
    chunks: list[str] = []
    with pytest.raises(CounselorError) as info:
        await _collect(TimedCounselor(inner, after_first_token_seconds=LIMIT), chunks)
    assert info.value.kind is FailureKind.TIMEOUT_AFTER_FIRST_TOKEN
    assert chunks == ["one"]
    assert inner.stream_obj.closed
