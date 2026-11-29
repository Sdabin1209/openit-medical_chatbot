"""When an access token counts as expired. The login's code exchange and the identity
adapter's refresh both stamp tokens with it, so a refreshed token behaves like a new one.
"""

from datetime import datetime, timedelta
from typing import Final

# Before the real expiry, so a token is refreshed before the provider would refuse it.
_MARGIN: Final = timedelta(seconds=10)


def access_expiry(now: datetime, expires_in: int) -> datetime:
    """The `access_expires_at` of a token that, at `now`, lives `expires_in` seconds."""
    return now + timedelta(seconds=expires_in) - _MARGIN
