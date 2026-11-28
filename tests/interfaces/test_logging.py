import json
import logging

import pytest
import structlog

from openit.interfaces.logging import configure_logging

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
