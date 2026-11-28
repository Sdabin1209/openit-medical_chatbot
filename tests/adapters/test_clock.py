"""The system clock."""

from datetime import UTC, datetime, timedelta

from openit.adapters.clock import SystemClock


def test_system_clock_is_utc() -> None:
    before = datetime.now(UTC)
    now = SystemClock().now()
    after = datetime.now(UTC)

    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)
    assert before <= now <= after
