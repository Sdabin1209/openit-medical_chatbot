"""Rate limits by patient and by address (phase 5 design §8, §15.3; ASVS 2.4.1, 6.1.1).

`limits` is called directly in a dependency or route, before the work it guards, so a
refused request locks no session and starts none of that work. Only a refused bearer
request is sure to have reached no identity provider: its check by address runs before
authentication (unless `OPENIT_ADDRESS_LIMITS` is `off`, which drops the checks by address,
ADR 0014), while the checks by patient need the patient that authentication names.
A refused request is not counted. The counts live in this process: there is one app
process (ADR 0004). The daily maintenance drops the keys whose window has emptied
(ruling R15).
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

# The limits keyed by client address; the installer can turn them off (ADR 0014).
ADDRESS_LIMITS: Final[frozenset[LimitName]] = frozenset({"auth", "bearer"})


class RateLimits:
    """Moving-window counts per limit name and key."""

    def __init__(
        self,
        storage: MemoryStorage,
        overrides: Mapping[LimitName, RateLimitItem] | None = None,
        *,
        address_limits: bool = True,
    ) -> None:
        self._address_limits = address_limits
        self._storage = storage
        self._limiter = MovingWindowRateLimiter(storage)
        self._limits = {**DEFAULT_LIMITS, **(overrides or {})}
        # Every key counted and not yet purged: the storage has no way to list them.
        self._keys: set[tuple[LimitName, str]] = set()

    def check(self, name: LimitName, key: str) -> None:
        """Count one request; raise `RateLimited` when `key` is over the limit of `name`."""
        if not self._address_limits and name in ADDRESS_LIMITS:
            return
        item = self._limits[name]
        self._keys.add((name, key))
        # The name is part of the key: two limits of one size would share a count.
        if self._limiter.hit(item, name, key):
            return
        reset = self._limiter.get_window_stats(item, name, key).reset_time
        raise RateLimited(retry_after=max(1, math.ceil(reset - time.time())))

    def purge(self) -> int:
        """Drop the keys with no request left in their window; the number dropped.

        `MemoryStorage` trims old entries but keeps every key it has seen, so the keys
        by address would only ever grow (ruling R15)."""
        purged = 0
        for name, key in list(self._keys):
            item = self._limits[name]
            # The storage's own timer thread trims a key under this lock; clearing it
            # meanwhile would raise there, with the key in the traceback.
            with self._storage.locks[item.key_for(name, key)]:
                if self._limiter.get_window_stats(item, name, key).remaining < item.amount:
                    continue
                self._limiter.clear(item, name, key)
            self._keys.discard((name, key))
            purged += 1
        return purged


def client_address(request: Request) -> str:
    """The key of the limits by address: the peer's address, which behind the reverse proxy
    uvicorn's proxy headers give as the real client's.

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
