"""When an access token counts as expired, for the login and the refresh alike."""

from datetime import UTC, datetime, timedelta

from openit.domain.token_expiry import access_expiry

NOW = datetime(2026, 11, 29, 12, 0, tzinfo=UTC)


def test_access_expiry_is_ten_seconds_before_the_real_expiry() -> None:
    assert access_expiry(NOW, 300) == NOW + timedelta(seconds=290)
    # A token shorter than the margin is already due for refresh.
    assert access_expiry(NOW, 5) == NOW - timedelta(seconds=5)
