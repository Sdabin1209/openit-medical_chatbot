import dataclasses
from collections.abc import AsyncIterator, Mapping
from typing import cast

import pytest

from openit.domain.ports import CounselorError, InterpreterError, PhraseBook, Ports
from openit.domain.types import AInput, AOutput, FailureKind, Questionnaire


class _FakeInterpreter:
    async def interpret(self, a_input: AInput) -> tuple[AOutput, str]:
        raise NotImplementedError


class _FakeCounselor:
    async def stream(self, b_input: Mapping[str, object]) -> AsyncIterator[str]:
        yield ""


def _ports() -> Ports:
    return Ports(
        interpreter=_FakeInterpreter(),
        counselor=_FakeCounselor(),
        phrase_book=cast(PhraseBook, object()),
        questionnaire=Questionnaire(url="u", version="1.2.0", title="t", items=()),
    )


def test_interpreter_error_carries_kind_and_raw() -> None:
    err = InterpreterError(FailureKind.FORMAT_VIOLATION, raw="{bad")
    assert err.kind is FailureKind.FORMAT_VIOLATION
    assert err.raw == "{bad"
    assert err.records == ()
    assert InterpreterError(FailureKind.NO_RESPONSE).raw is None


def test_counselor_error_carries_kind() -> None:
    assert CounselorError(FailureKind.TRUNCATED).kind is FailureKind.TRUNCATED


def test_ports_is_frozen() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        _ports().interpreter = _FakeInterpreter()  # type: ignore[misc]
