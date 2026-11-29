"""Rate limits by patient and by address (phase 5 design §8, §15.3; ASVS 2.4.1, 6.1.1).

`limits` is called directly in a dependency or route, before the work it guards, so a
refused request locks no session and starts none of that work. Only a refused bearer
request is sure to have reached no identity provider: its check by address runs before
authentication, while the checks by patient need the patient that authentication names.
A refused request is not counted. The counts live in this process: there is one app
process (ADR 0004).
"""

import ipaddress
import math
import time
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final, Literal

from fastapi import Request
from limits import RateLimitItem, RateLimitItemPerHour, RateLimitItemPerMinute
from limits.storage import MemoryStorage
from limits.strategies import MovingWindowRateLimiter

from openit.application.errors import RateLimited

LimitName = Literal["turn", "session_start", "api_key_issue", "auth", "bearer"]

# More than a person reaches by hand (design §8, §15.3).
DEFAULT_LIMITS: Final[Mapping[LimitName, RateLimitItem]] = MappingProxyType(
    {
        # Keyed by patient.
        "turn": RateLimitItemPerMinute(30),
        "session_start": RateLimitItemPerHour(10),
        "api_key_issue": RateLimitItemPerHour(10),
        # Keyed by client address, before authentication.
        "auth": RateLimitItemPerMinute(30),
        "bearer": RateLimitItemPerMinute(60),
    }
)


class RateLimits:
    """Moving-window counts per limit name and key."""

    def __init__(
        self, storage: MemoryStorage, overrides: Mapping[LimitName, RateLimitItem] | None = None
    ) -> None:
        self._limiter = MovingWindowRateLimiter(storage)
        self._limits = {**DEFAULT_LIMITS, **(overrides or {})}

    def check(self, name: LimitName, key: str) -> None:
        """Count one request; raise `RateLimited` when `key` is over the limit of `name`."""
        item = self._limits[name]
        # The name is part of the key: two limits of one size would share a count.
        if self._limiter.hit(item, name, key):
            return
        reset = self._limiter.get_window_stats(item, name, key).reset_time
        raise RateLimited(retry_after=max(1, math.ceil(reset - time.time())))


def client_address(request: Request) -> str:
    """The key of the limits by address: the peer's address, which behind Caddy uvicorn's
    proxy headers give as the real client's.

    An IPv6 address counts as its /64 (ruling R15): one subscriber holds the whole /64,
    so a key per address would neither limit them nor stay small."""
    if request.client is None:
        return "unknown"
    host = request.client.host
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host
    if not isinstance(address, ipaddress.IPv6Address):
        return host
    # A dual-stack socket shows IPv4 peers like this; their /64 would be one for all.
    if address.ipv4_mapped is not None:
        return str(address.ipv4_mapped)
    return str(ipaddress.IPv6Network((int(address), 64), strict=False))
