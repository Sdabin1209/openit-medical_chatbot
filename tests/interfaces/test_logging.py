import asyncio
import gc
import json
import logging
import warnings
from collections.abc import Iterator

import pytest
import structlog

from openit.interfaces.logging import THIRD_PARTY_EVENT, configure_logging

ALLOWED = {"timestamp", "level", "event", "session_id", "turn_seq", "request_id", "error_kind"}


def _lines(text: str) -> list[dict[str, object]]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_log_line_is_json_with_allowed_fields_only(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    log = logging.getLogger("openit.test")
    try:
        raise ValueError("secret patient words")
    except ValueError:
        log.error(
            "turn_failed",
            exc_info=True,
            stack_info=True,
            extra={"utterance": "환자 말", "session_id": "s1", "error_kind": "internal:ValueError"},
        )
    structlog.get_logger("openit.native").info(
        "native_event", session_id="s2", turn_seq=3, reply="상담원 말"
    )
    out = capsys.readouterr()
    text = out.out + out.err
    assert "환자 말" not in text
    assert "상담원 말" not in text
    assert "secret patient words" not in text
    assert "Traceback" not in text
    lines = _lines(text)
    assert len(lines) == 2
    for line in lines:
        assert set(line) <= ALLOWED
        assert {"timestamp", "level", "event"} <= set(line)
        assert str(line["timestamp"]).endswith("Z")
    assert lines[0]["session_id"] == "s1"
    assert lines[0]["error_kind"] == "internal:ValueError"
    assert lines[0]["level"] == "error"
    assert lines[1]["session_id"] == "s2"
    assert lines[1]["turn_seq"] == 3


def test_contextvars_request_id_is_logged(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    with structlog.contextvars.bound_contextvars(request_id="r-1"):
        structlog.get_logger("openit.ctx").info("hello")
    (line,) = _lines(capsys.readouterr().err + "")
    assert line["request_id"] == "r-1"


def test_configure_logging_is_idempotent_and_disables_uvicorn_access() -> None:
    configure_logging()
    configure_logging()
    marked = [h for h in logging.getLogger().handlers if getattr(h, "_openit", False)]
    assert len(marked) == 1
    assert logging.getLogger("uvicorn.access").disabled is True


@pytest.fixture
def captured_warnings() -> Iterator[None]:
    """Hook warnings into logging afresh, and unhook them again afterwards. pytest puts its
    own `showwarning` back around every test, which an earlier hook would not notice."""
    logging.captureWarnings(False)
    try:
        yield
    finally:
        logging.captureWarnings(False)


def test_third_party_record_keeps_no_text(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    logging.getLogger("sqlalchemy.pool").warning(
        "connection to %s failed after %s",
        "postgresql+asyncpg://user:SECRET-PW@db/openit",
        "환자 말: 두통이 있어요",
        extra={"session_id": "s1", "error_kind": "chosen-by-library"},
    )
    text = capsys.readouterr().err
    assert "SECRET-PW" not in text
    assert "postgresql" not in text
    assert "환자 말" not in text
    (line,) = _lines(text)
    assert set(line) == {"timestamp", "level", "event"}
    assert line["event"] == THIRD_PARTY_EVENT
    assert line["level"] == "warning"


def test_unretrieved_task_exception_keeps_only_its_class(
    capsys: pytest.CaptureFixture[str],
) -> None:
    configure_logging()

    async def fail() -> None:
        raise ValueError("환자 말: 두통이 있어요")

    loop = asyncio.new_event_loop()
    try:
        task = loop.create_task(fail())
        loop.run_until_complete(asyncio.sleep(0.01))
        assert task.done()
        del task  # asyncio logs "Task exception was never retrieved" when it goes
        gc.collect()
    finally:
        loop.close()
    text = capsys.readouterr().err
    assert "환자 말" not in text
    assert "never retrieved" not in text
    assert "Traceback" not in text
    (line,) = _lines(text)
    assert line == {
        "timestamp": line["timestamp"],
        "level": "error",
        "event": THIRD_PARTY_EVENT,
        "error_kind": "ValueError",
    }


@pytest.mark.usefixtures("captured_warnings")
def test_warning_is_json_without_its_text(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    with warnings.catch_warnings():
        warnings.simplefilter("always")
        warnings.warn("PATIENT 두통이 있어요", UserWarning, stacklevel=1)
    text = capsys.readouterr().err
    assert "PATIENT" not in text
    assert "두통" not in text
    (line,) = _lines(text)
    assert set(line) == {"timestamp", "level", "event"}
    assert line["event"] == THIRD_PARTY_EVENT
    assert line["level"] == "warning"


def test_openit_records_keep_their_fixed_message(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    logging.getLogger("openit").info("service started")
    logging.getLogger("openit.application.turns").warning("turn discarded")
    logging.getLogger("openitx").info("not ours")
    events = [line["event"] for line in _lines(capsys.readouterr().err)]
    assert events == ["service started", "turn discarded", THIRD_PARTY_EVENT]
