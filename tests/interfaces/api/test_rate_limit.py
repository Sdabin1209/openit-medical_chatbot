"""Rate limits by patient and by address, applied before any work starts (phase 5 design
§8, §15.3; ASVS 2.4.1). A refused request locks no session; a refused bearer request
also reaches no identity provider."""

import dataclasses
import json
import time
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI, Request
from limits import RateLimitItemPerMinute, RateLimitItemPerSecond
from limits.storage import MemoryStorage

from openit.application.errors import RateLimited
from openit.domain.types import Introspection, PatientId
from openit.interfaces.api.app import create_api
from openit.interfaces.api.rate_limit import LimitName, RateLimits, client_address
from openit.interfaces.logging import configure_logging
from tests.application.test_turns import next_no
from tests.domain.turn.fakes import FakeCounselor, FakeInterpreter
from tests.interfaces.api.conftest import ROLE, ApiSetup, client_for

pytestmark = pytest.mark.asyncio

NEAR = "192.0.2.1"
FAR = "192.0.2.2"


def _from(app: FastAPI, address: str) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, client=(address, 50000))
    return httpx.AsyncClient(transport=transport, base_url="http://test")


@pytest.mark.parametrize(
    ("name", "allowed", "window"),
    [
        ("turn", 30, 60),
        ("session_start", 10, 3600),
        ("api_key_issue", 10, 3600),
        ("auth", 30, 60),
        ("bearer", 60, 60),
    ],
)
async def test_default_limits(name: LimitName, allowed: int, window: int) -> None:
    limits = RateLimits(MemoryStorage())
    for _ in range(allowed):
        limits.check(name, "k")

    with pytest.raises(RateLimited) as refused:
        limits.check(name, "k")

    assert window - 5 <= refused.value.retry_after <= window


async def test_limits_off_count_nothing_by_address_but_still_by_patient() -> None:
    limits = RateLimits(MemoryStorage(), address_limits=False)
    for _ in range(100):
        limits.check("auth", "k")
        limits.check("bearer", "k")

    for _ in range(30):
        limits.check("turn", "k")
    with pytest.raises(RateLimited):
        limits.check("turn", "k")


async def test_purge_drops_only_keys_with_an_empty_window() -> None:
    # Ruling R15: the storage trims old entries but keeps every key it has seen.
    storage = MemoryStorage()
    limits = RateLimits(
        storage, {"bearer": RateLimitItemPerSecond(1), "turn": RateLimitItemPerMinute(1)}
    )
    limits.check("bearer", NEAR)
    limits.check("bearer", FAR)
    limits.check("turn", "a")
    assert limits.purge() == 0
    time.sleep(1.05)

    assert limits.purge() == 2

    assert len(storage.events) == 1
    with pytest.raises(RateLimited):
        limits.check("turn", "a")
    limits.check("bearer", NEAR)
    assert len(storage.events) == 2
    assert limits.purge() == 0


async def test_limits_count_per_name_and_key() -> None:
    limits = RateLimits(MemoryStorage())
    for _ in range(30):
        limits.check("turn", "a")
    with pytest.raises(RateLimited):
        limits.check("turn", "a")

    # Another patient, and another name with the same value, have their own counts.
    limits.check("turn", "b")
    limits.check("auth", "a")


async def test_retry_after_is_the_time_left_and_at_least_one_second(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = time.time()
    monkeypatch.setattr(time, "time", lambda: now)
    limits = RateLimits(MemoryStorage(), {"turn": RateLimitItemPerMinute(1)})
    limits.check("turn", "a")

    waits = []
    for elapsed in (0.0, 50.5, 59.999, 60.0):
        monkeypatch.setattr(time, "time", lambda at=now + elapsed: at)
        with pytest.raises(RateLimited) as refused:
            limits.check("turn", "a")
        waits.append(refused.value.retry_after)
    # The window moves: refused requests did not count, so the slot is free again.
    monkeypatch.setattr(time, "time", lambda: now + 60.1)
    limits.check("turn", "a")

    assert waits == [60, 10, 1, 1]


async def test_turn_limit_rejects_before_lock(api: ApiSetup) -> None:
    session = await api.put()
    counselor = FakeCounselor(["안녕"])
    async with client_for(api.app(counselor=counselor)) as client:
        # Every attempt counts, whatever the turn then finds.
        missing = [
            (await client.post(f"/api/v1/sessions/{uuid4()}/turns", json={})).status_code
            for _ in range(30)
        ]
        limited = await client.post(f"/api/v1/sessions/{session.id}/turns", json={})
        other = await client.post(
            f"/api/v1/sessions/{uuid4()}/turns", json={}, headers={"X-Test-Patient": "p2"}
        )

    assert missing == [404] * 30
    assert limited.status_code == 429
    assert other.status_code == 404
    stored = await api.setup.stored(session.id)
    assert stored.processing_token is None
    assert stored.processing_since is None
    assert stored.turn_count == 0
    assert counselor.calls == []


async def test_revisits_count_against_the_turn_limit(api: ApiSetup) -> None:
    session = await api.put()
    revisit = {"item_id": "Q1.D01", "after_seq": 0}
    async with client_for(api.app()) as client:
        turns = [
            (await client.post(f"/api/v1/sessions/{uuid4()}/turns", json={})).status_code
            for _ in range(15)
        ]
        revisits = [
            (await client.post(f"/api/v1/sessions/{uuid4()}/revisit", json=revisit)).status_code
            for _ in range(15)
        ]
        limited = await client.post(f"/api/v1/sessions/{session.id}/revisit", json=revisit)

    assert turns + revisits == [404] * 30
    assert limited.status_code == 429
    assert (await api.setup.stored(session.id)).processing_token is None


async def test_session_start_limited_per_patient(api: ApiSetup) -> None:
    async with client_for(api.app()) as client:
        started = [(await client.post("/api/v1/sessions")).status_code for _ in range(10)]
        limited = await client.post("/api/v1/sessions")
        listed = await client.get("/api/v1/sessions")
        other = await client.post("/api/v1/sessions", headers={"X-Test-Patient": "p2"})

    assert started == [201] * 10
    assert limited.status_code == 429
    assert len(listed.json()) == 10  # the refused request created nothing
    assert other.status_code == 201


async def test_bearer_attempts_limited_per_address(
    api: ApiSetup, monkeypatch: pytest.MonkeyPatch
) -> None:
    introspected: list[str] = []
    introspect = api.idp.introspect

    async def counting(token: str) -> Introspection:
        introspected.append(token)
        return await introspect(token)

    monkeypatch.setattr(api.idp, "introspect", counting)
    api.idp.add_user("alice", roles=(ROLE,))
    issued = await api.api_keys.issue(PatientId("alice"), "laptop")
    good = {"Authorization": f"Bearer {api.idp.key_token(issued.client_id)}"}
    bad = {"Authorization": "Bearer nope"}
    app = api.authenticating_app()

    async with _from(app, NEAR) as near, _from(app, FAR) as far:
        # Without a bearer token there is nothing to try, so nothing is counted.
        none = [(await near.get("/api/v1/sessions")).status_code for _ in range(61)]
        tried = [(await near.get("/api/v1/sessions", headers=bad)).status_code for _ in range(60)]
        asked = len(introspected)
        limited = [await near.get("/api/v1/sessions", headers=h) for h in (bad, good)]
        asked_when_limited = len(introspected) - asked
        elsewhere = await far.get("/api/v1/sessions", headers=good)

    assert none == [401] * 61
    assert tried == [401] * 60
    assert [response.status_code for response in limited] == [429, 429]
    assert asked_when_limited == 0
    assert elsewhere.status_code == 200


async def test_retry_after_header(api: ApiSetup, capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging()
    services = dataclasses.replace(
        api.services(),
        rate_limits=RateLimits(MemoryStorage(), {"bearer": RateLimitItemPerMinute(1)}),
    )
    headers = {"Authorization": "Bearer nope"}
    capsys.readouterr()
    async with client_for(create_api(services)) as client:
        await client.get("/api/v1/sessions", headers=headers)
        response = await client.get("/api/v1/sessions", headers=headers)

    assert response.status_code == 429
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["status"] == 429
    assert 55 <= int(response.headers["Retry-After"]) <= 60
    lines = [
        json.loads(line) for line in capsys.readouterr().err.splitlines() if line.startswith("{")
    ]
    kinds = [line["error_kind"] for line in lines if "error_kind" in line]
    assert kinds == ["auth:inactive", "auth:rate_limited"]


async def test_client_address_is_the_peer_or_unknown() -> None:
    assert _address(NEAR) == NEAR
    assert _address(None) == "unknown"


def _address(host: str | None) -> str:
    client = None if host is None else (host, 1)
    return client_address(Request({"type": "http", "headers": [], "client": client}))


@pytest.mark.parametrize(
    ("host", "key"),
    [
        # IPv6: one key per /64, the network a single subscriber holds (ruling R15).
        ("2001:db8:1:2::1", "2001:db8:1:2::/64"),
        ("2001:db8:1:2:ffff:ffff:ffff:ffff", "2001:db8:1:2::/64"),
        ("2001:0DB8:0001:0002:0000:0000:0000:0001", "2001:db8:1:2::/64"),
        ("2001:db8:1:3::1", "2001:db8:1:3::/64"),
        ("fe80::1%eth0", "fe80::/64"),
        # An IPv4-mapped address is that IPv4 host, not part of one shared ::/64.
        ("::ffff:192.0.2.1", "192.0.2.1"),
        # IPv4, and anything that is not an address, stay as they are.
        ("192.0.2.1", "192.0.2.1"),
        ("testclient", "testclient"),
    ],
)
async def test_client_address_groups_ipv6_by_its_64(host: str, key: str) -> None:
    assert _address(host) == key


async def test_one_ipv6_64_shares_a_limit(api: ApiSetup) -> None:
    services = dataclasses.replace(
        api.services(),
        rate_limits=RateLimits(MemoryStorage(), {"bearer": RateLimitItemPerMinute(1)}),
    )
    app = create_api(services)
    bad = {"Authorization": "Bearer nope"}
    statuses = []
    for address in ("2001:db8:1:2::1", "2001:db8:1:2::2", "2001:db8:1:3::1"):
        async with _from(app, address) as client:
            statuses.append((await client.get("/api/v1/sessions", headers=bad)).status_code)

    assert statuses == [401, 429, 401]


async def test_web_and_api_share_the_turn_limit(api: ApiSetup) -> None:
    from limits import RateLimitItemPerMinute

    from openit.interfaces.api.auth import CSRF_HEADER, SESSION_COOKIE

    api.idp.add_user("p1", roles=(ROLE,))
    web = await api.auth.start_session(api.idp.login("p1"), "p1", None)
    key = await api.api_keys.issue(PatientId("p1"), "k")
    headers = {"Cookie": f"{SESSION_COOKIE}={web.session_id}", CSRF_HEADER: web.csrf_token}
    bearer = {"Authorization": f"Bearer {api.idp.key_token(key.client_id)}"}
    session = await api.put()
    services = dataclasses.replace(
        api.services(FakeInterpreter(next_no()), FakeCounselor(["a"], ["b"])),
        rate_limits=RateLimits(MemoryStorage(), {"turn": RateLimitItemPerMinute(2)}),
    )
    async with client_for(create_api(services)) as client:
        via_api = await client.post(f"/api/v1/sessions/{session.id}/turns", json={}, headers=bearer)
        via_web = await client.post(
            f"/account/sessions/{session.id}/turns", json={"utterance": "아니요"}, headers=headers
        )
        refused_web = await client.post(
            f"/account/sessions/{session.id}/turns", json={}, headers=headers
        )
        refused_api = await client.post(
            f"/api/v1/sessions/{session.id}/turns", json={}, headers=bearer
        )

    assert via_api.status_code == 200
    assert via_web.status_code == 200
    assert refused_web.status_code == refused_api.status_code == 429
    assert refused_web.headers["retry-after"]
    assert refused_web.json()["type"] == "/problems/rate-limited"
