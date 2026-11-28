"""JSON logs. Only the fields requirements §9 allows leave the process (design §11, §15.16)."""

import logging
import sys

import structlog
from structlog.typing import EventDict, WrappedLogger

# Session ID, turn sequence, request ID, error kind, and the time (plus level and event name).
ALLOWED_FIELDS = frozenset(
    {"timestamp", "level", "event", "session_id", "turn_seq", "request_id", "error_kind"}
)
_EXTRA_FIELDS = {"session_id", "turn_seq", "request_id", "error_kind"}


def _keep_allowed_fields(_logger: WrappedLogger, _method: str, event_dict: EventDict) -> EventDict:
    """Last processor: drops patient words, exception text, tracebacks, and everything else."""
    return {key: value for key, value in event_dict.items() if key in ALLOWED_FIELDS}


def configure_logging() -> None:
    """Route structlog and stdlib logging to one JSON handler. Safe to call repeatedly."""
    timestamper = structlog.processors.TimeStamper(fmt="iso", utc=True)
    shared: list[structlog.typing.Processor] = [
        structlog.contextvars.merge_contextvars,
        structlog.stdlib.add_log_level,
        timestamper,
    ]
    foreign_pre_chain: list[structlog.typing.Processor] = [
        structlog.stdlib.ExtraAdder(allow=_EXTRA_FIELDS),
        *shared,
    ]
    formatter = structlog.stdlib.ProcessorFormatter(
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            _keep_allowed_fields,
            structlog.processors.JSONRenderer(ensure_ascii=False),
        ],
        foreign_pre_chain=foreign_pre_chain,
    )
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(formatter)
    handler._openit = True  # type: ignore[attr-defined]  # marks our handler for idempotence

    root = logging.getLogger()
    for existing in [h for h in root.handlers if getattr(h, "_openit", False)]:
        root.removeHandler(existing)
    root.addHandler(handler)
    root.setLevel(logging.INFO)

    structlog.configure(
        processors=[*shared, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    # uvicorn configures its own loggers at startup (non-JSON handlers, tracebacks). Take them
    # over: no handlers of their own, records go to the root JSON handler.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    # HTTP client libraries log request URLs at INFO; keep them quiet.
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)
    # The access log carries addresses, paths and IPs; it stays off.
    logging.getLogger("uvicorn.access").disabled = True
