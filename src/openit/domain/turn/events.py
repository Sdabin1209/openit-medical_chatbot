"""Custom stream events the turn nodes write through `get_stream_writer()`."""

from openit.domain.types import ModelErrorRecord


def model_error_event(record: ModelErrorRecord) -> dict[str, object]:
    """The custom stream event for a record; `ModelErrorRecord.model_validate` reads it back."""
    return {"type": "model_error", **record.model_dump(mode="json")}


def token_event(text: str) -> dict[str, object]:
    return {"type": "token", "text": text}
