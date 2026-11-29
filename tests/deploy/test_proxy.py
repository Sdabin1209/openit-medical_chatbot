"""The bundle's proxy (phase 7 part 2 design §6, §7; carryover "Proxy", "Rate limits at
the proxy"; requirements Q91-Q94; release gate: ruling R23).

One install with limits by address `off`, then, last in the file, the same install with
them `on`. Requests go to the published loopback ports under the real names
(proxy_support.py). An answer "from the proxy" is nginx's own; no service saw the request.
"""

import json
import re
import socket
import ssl
import subprocess
import time
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager
from typing import Any, Final
from uuid import uuid4

import httpx
import pytest
from playwright.async_api import Page, Response, async_playwright, expect

from tests.deploy.compose_support import AUTH_DOMAIN, DOMAIN, Bundle, bundle
from tests.deploy.proxy_support import (
    ACCOUNT_CONSOLE,
    APP,
    AUTH,
    MASTER,
    PASSWORD,
    REALM_URL,
    Operator,
    Proxy,
    account_token,
    submit,
    web_login,
)
from tests.support.browser import browser_server_on
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import new_otp_secret, totp

pytestmark = pytest.mark.integration

HSTS: Final = "max-age=31536000; includeSubDomains"


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _require_docker() -> None:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")


# --- A proxy that must not start ---------------------------------------------------------


def test_a_wrong_address_limits_value_stops_the_proxy(tmp_path_factory: Any) -> None:
    """Q92: `on` or `off`. The proxy includes `limits-<value>.conf`."""
    _require_docker()
    with bundle(
        tmp_path_factory.mktemp("limits"), env={"OPENIT_ADDRESS_LIMITS": "maybe"}
    ) as install:
        result = install.compose(
            "up", "--detach", "--wait", "--wait-timeout", "60", "--no-deps", "proxy", check=False
        )

        assert result.returncode != 0
        logs = install.logs(["proxy"], tail=100)
        assert "limits-maybe.conf" in logs, logs or result.stderr


# --- The running install ----------------------------------------------------------------


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    _require_docker()
    with bundle(tmp_path_factory.mktemp("proxy")) as install:
        install.up()
        yield install


@pytest.fixture(scope="module")
def proxy(running: Bundle) -> Proxy:
    return Proxy(running)


@pytest.fixture
def client(proxy: Proxy) -> Iterator[httpx.Client]:
    with proxy.client() as browser:
        yield browser


@pytest.fixture
def operator(running: Bundle, proxy: Proxy) -> Iterator[Operator]:
    with proxy.client() as browser:
        yield Operator(browser, running.values["OPENIT_KEYCLOAK_CONFIG_SECRET"])


def test_the_app_believes_forwarded_headers_from_the_proxy_alone(running: Bundle) -> None:
    networks = running.containers()["proxy"]["NetworkSettings"]["Networks"]
    assert set(networks) == {f"{running.project}_edge", f"{running.project}_public"}
    environment = running.exec("app", "env").stdout.splitlines()
    address = networks[f"{running.project}_edge"]["IPAddress"]
    assert f"OPENIT_FORWARDED_ALLOW_IPS={address}" in environment


# --- TLS and names ----------------------------------------------------------------------


def _handshake(
    proxy: Proxy, port: int, name: str, version: ssl.TLSVersion, ciphers: str | None = None
) -> str:
    """The TLS version agreed on; raises ssl.SSLError when there is none."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(str(proxy.certificate))
    context.check_hostname = False
    # Let this client offer what OpenSSL would otherwise keep to itself.
    context.set_ciphers(f"{ciphers or 'DEFAULT'}:@SECLEVEL=0")
    context.minimum_version = context.maximum_version = version
    with (
        socket.create_connection(("127.0.0.1", proxy.ports[port]), timeout=10) as plain,
        context.wrap_socket(plain, server_hostname=name) as secured,
    ):
        agreed = secured.version()
    assert agreed is not None
    return agreed


_SERVERS: Final = ((443, DOMAIN), (443, AUTH_DOMAIN), (8443, AUTH_DOMAIN))


# Offering TLS 1.1 is the point; Python deprecates the name.
@pytest.mark.filterwarnings("ignore:ssl.TLSVersion.TLSv1_1 is deprecated:DeprecationWarning")
@pytest.mark.parametrize(("port", "name"), _SERVERS)
def test_tls_is_1_2_or_1_3_with_forward_secret_aead(proxy: Proxy, port: int, name: str) -> None:
    """ASVS 12.1.1, 12.1.2."""
    v12, v13 = ssl.TLSVersion.TLSv1_2, ssl.TLSVersion.TLSv1_3
    assert _handshake(proxy, port, name, v13) == "TLSv1.3"
    assert _handshake(proxy, port, name, v12, "ECDHE-ECDSA-AES128-GCM-SHA256") == "TLSv1.2"
    with pytest.raises(ssl.SSLError):
        _handshake(proxy, port, name, ssl.TLSVersion.TLSv1_1)
    with pytest.raises(ssl.SSLError):  # CBC
        _handshake(proxy, port, name, v12, "ECDHE-ECDSA-AES128-SHA")


@pytest.mark.parametrize("port", [443, 8443])
def test_a_name_of_no_server_gets_no_handshake(proxy: Proxy, port: int) -> None:
    with pytest.raises(ssl.SSLError):
        _handshake(proxy, port, "other.test", ssl.TLSVersion.TLSv1_3)


def test_a_host_of_no_server_gets_no_answer(proxy: Proxy) -> None:
    with pytest.raises(ConnectionError):
        proxy.raw("GET", "other.test", "/", port=80)
    # A good TLS name and then another `Host`.
    with (
        socket.create_connection(("127.0.0.1", proxy.ports[443]), timeout=10) as plain,
        proxy.context().wrap_socket(plain, server_hostname=DOMAIN) as secured,
    ):
        secured.sendall(b"GET / HTTP/1.1\r\nHost: other.test\r\n\r\n")
        assert secured.recv(1) == b""


# --- Headers -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "port", "path", "status"),
    [
        (DOMAIN, 443, "/", 200),
        (DOMAIN, 443, "/account/session", 401),
        (DOMAIN, 443, "/no-such-path", 404),
        (DOMAIN, 443, "/metrics", 404),  # the proxy's own answer
        (AUTH_DOMAIN, 443, "/realms/openit/.well-known/openid-configuration", 200),
        (AUTH_DOMAIN, 443, "/realms/openit/account/", 200),
        (AUTH_DOMAIN, 443, "/realms/master/", 404),  # the proxy's own answer
        (AUTH_DOMAIN, 443, "/realms/openit/;", 400),
        (AUTH_DOMAIN, 8443, "/realms/master/.well-known/openid-configuration", 200),
    ],
)
def test_every_answer_carries_one_hsts_header(
    proxy: Proxy, host: str, port: int, path: str, status: int
) -> None:
    """ASVS 3.4.1. Keycloak sends one of its own; the proxy's replaces it."""
    answer = proxy.raw("GET", host, path, port=port)

    assert answer.status == status, answer.body
    assert answer.all("Strict-Transport-Security") == [HSTS]
    assert answer.all("Server") == ["nginx"]


_DIRECT = """
import json, sys, urllib.request, urllib.error
found = {}
for path in sys.argv[1:]:
    try:
        response = urllib.request.urlopen('http://127.0.0.1:8000' + path, timeout=10)
    except urllib.error.HTTPError as error:
        response = error
    found[path] = [response.status, list(response.headers.items())]
print(json.dumps(found))
"""
_APP_HEADERS: Final = (
    "Content-Security-Policy",
    "X-Content-Type-Options",
    "Referrer-Policy",
    "Cache-Control",
    "Content-Type",
)


def test_the_apps_headers_pass_unchanged(running: Bundle, proxy: Proxy) -> None:
    """Carryover: nginx adds no CSP, nosniff or Referrer-Policy of its own on the app's
    host, overrides no caching and keeps no cache."""
    index = proxy.raw("GET", DOMAIN, "/").body.decode()
    asset = re.search(r'"(/assets/[^"]+)"', index)
    assert asset is not None, index
    paths = ["/", asset[1], "/account/session"]
    direct = json.loads(running.python("app", _DIRECT, *paths))

    for path in paths:
        through = proxy.raw("GET", DOMAIN, path)
        status, headers = direct[path]
        assert through.status == status, path
        for name in _APP_HEADERS:
            sent = [value for found, value in headers if found.lower() == name.lower()]
            assert len(sent) == 1 and through.all(name) == sent, (path, name)
    assert proxy.raw("GET", DOMAIN, asset[1]).all("Cache-Control") == [
        "public, max-age=31536000, immutable"
    ]
    assert proxy.raw("GET", DOMAIN, "/").all("Cache-Control") == ["no-store"]


def test_keycloak_keeps_its_own_policy(proxy: Proxy) -> None:
    answer = proxy.raw("GET", AUTH_DOMAIN, "/realms/openit/account/")
    assert len(answer.all("Content-Security-Policy")) == 1
    assert answer.all("X-Content-Type-Options") == ["nosniff"]


# --- HTTP --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("host", "path"),
    [
        (DOMAIN, "/"),
        (DOMAIN, "/keys"),
        (DOMAIN, "/login-error"),
        (DOMAIN, "/sessions/5b0e"),
        (DOMAIN, "/sessions/5b0e/form?x=1"),
        (AUTH_DOMAIN, "/realms/openit/account"),
        (AUTH_DOMAIN, "/realms/openit/account/"),
        (AUTH_DOMAIN, "/admin/openit/console/"),
    ],
)
def test_http_sends_a_screen_to_https(proxy: Proxy, host: str, path: str) -> None:
    for method in ("GET", "HEAD"):
        answer = proxy.raw(method, host, path, port=80)

        assert answer.status == 308, method
        assert answer.all("Location") == [f"https://{host}{path}"]


@pytest.mark.parametrize(
    ("method", "host", "path"),
    [
        ("GET", DOMAIN, "/api"),
        ("GET", DOMAIN, "/api/v1/sessions"),
        ("GET", DOMAIN, "//api/v1/sessions"),
        ("GET", DOMAIN, "/sessions/../api/v1/sessions"),
        ("GET", DOMAIN, "/account/session"),
        ("GET", DOMAIN, "/auth/login"),
        ("GET", DOMAIN, "/healthz"),
        ("GET", DOMAIN, "/metrics"),
        ("POST", DOMAIN, "/"),
        ("POST", DOMAIN, "/api/v1/sessions"),
        ("GET", AUTH_DOMAIN, "/"),
        ("GET", AUTH_DOMAIN, "/realms/openit/protocol/openid-connect/token"),
        ("GET", AUTH_DOMAIN, "/realms/openit/account/credentials"),
        ("GET", AUTH_DOMAIN, "/admin/realms/openit/users"),
        ("GET", AUTH_DOMAIN, "/realms/master/"),
        ("POST", AUTH_DOMAIN, "/realms/openit/account/"),
    ],
)
def test_http_refuses_everything_else(proxy: Proxy, method: str, host: str, path: str) -> None:
    """ASVS 4.1.2: nothing that is not a screen is redirected."""
    answer = proxy.raw(method, host, path, port=80)

    assert answer.status == 403 and answer.from_proxy
    assert not answer.all("Location")


# --- Methods and bodies -----------------------------------------------------------------


@pytest.mark.parametrize(("host", "port"), [(DOMAIN, 443), (AUTH_DOMAIN, 443), (DOMAIN, 80)])
def test_trace_is_refused(proxy: Proxy, host: str, port: int) -> None:
    """ASVS 13.4.4."""
    path = "/" if host == DOMAIN else "/realms/openit/"
    answer = proxy.raw("TRACE", host, path, port=port)
    assert answer.status == 405 and answer.from_proxy


def test_the_app_gets_only_the_methods_it_uses(proxy: Proxy) -> None:
    for method in ("PUT", "PATCH", "OPTIONS", "PROPFIND"):
        answer = proxy.raw(method, DOMAIN, "/account/sessions")
        assert answer.status == 405 and answer.from_proxy, method
    for method in ("GET", "POST", "DELETE"):
        answer = proxy.raw(method, DOMAIN, f"/api/v1/sessions/{uuid4()}")
        assert not answer.from_proxy, method
    # HEAD goes on to the app, which answers it with its own headers.
    assert proxy.raw("HEAD", DOMAIN, "/").all("Content-Security-Policy")


_LIMIT: Final = 64 * 1024


@pytest.mark.parametrize(
    "url",
    [f"{APP}/api/v1/sessions", f"{REALM_URL}/protocol/openid-connect/token"],
)
def test_a_large_request_body_is_refused(client: httpx.Client, url: str) -> None:
    """ASVS 15.2.2, with and without a declared length."""
    allowed = client.post(url, content=b"x" * _LIMIT)
    assert allowed.status_code != 413 and "<center>nginx</center>" not in allowed.text

    for content in (b"x" * (_LIMIT + 1), iter([b"x" * 40_000, b"x" * 40_000])):
        refused = client.post(url, content=content)
        assert refused.status_code == 413, refused.text


# --- Blocked paths on the service's host ---------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/metrics",
        "/metrics/",
        "/metrics?x=1",
        "//metrics",
        "/%6Detrics",
        "/./metrics",
        "/x/../metrics",
        "/x/%2e%2e/metrics",
        "/%2Fmetrics",
        "/readyz",
        "/readyz/",
        "//readyz",
        "/%72eadyz",
        "/account/../readyz",
        "/x%2F..%2Freadyz",
    ],
)
def test_metrics_and_readiness_stay_inside(proxy: Proxy, path: str) -> None:
    """ASVS 13.4.5."""
    answer = proxy.raw("GET", DOMAIN, path)
    assert answer.status == 404 and answer.from_proxy, answer.body


@pytest.mark.parametrize("path", ["/metrics;x", "/METRICS", "/readyz;x", "/READYZ"])
def test_no_other_spelling_reaches_them(proxy: Proxy, path: str) -> None:
    """These go on to the app, which has no such route."""
    answer = proxy.raw("GET", DOMAIN, path)
    assert answer.status == 404 and b"http_requests" not in answer.body
    assert b"checks" not in answer.body


def test_liveness_is_open(proxy: Proxy) -> None:
    answer = proxy.raw("GET", DOMAIN, "/healthz")
    assert (answer.status, json.loads(answer.body)) == (200, {"status": "ok"})


# --- The login server's host -------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/realms/openit/.well-known/openid-configuration", 200),
        ("/realms/openit/protocol/openid-connect/certs", 200),
        ("/.well-known/oauth-authorization-server/realms/openit", 200),
        ("/realms/openit/account/", 200),
        ("/admin/openit/console/", 200),
        # Keycloak asks for the admin's token.
        ("/admin/serverinfo", 401),
        ("/admin/realms/openit", 401),
        ("/admin/realms/openit/users", 401),
    ],
)
def test_the_allowed_paths_reach_keycloak(proxy: Proxy, path: str, status: int) -> None:
    answer = proxy.raw("GET", AUTH_DOMAIN, path)
    assert answer.status == status and not answer.from_proxy, answer.body


@pytest.mark.parametrize(
    "path",
    [
        "/",
        "/health",
        "/metrics",
        "/realms/openit",
        "/realms/openitx/",
        "/REALMS/openit/",
        "/realms/master",
        "/realms/master/.well-known/openid-configuration",
        "/realms/master/protocol/openid-connect/token",
        "/.well-known/oauth-authorization-server/realms/master",
        "/admin",
        "/admin/",
        "/admin/master/console/",
        "/admin/realms",
        "/admin/realms/master",
        "/admin/realms/openitx",
        "//realms/master/",
        "/realms//master/",
        "/realms/openit/../master/",
        "/realms/openit/%2e%2e/master/",
        "/realms/openit/..%2Fmaster/",
        "/resources/../realms/master/",
        "/admin/realms/openit/../master",
        "/admin/realms/openit/..%2F..%2Fmaster",
        "/admin/openit/../master/console/",
    ],
)
def test_the_rest_of_keycloak_is_closed(proxy: Proxy, path: str) -> None:
    """Q94: `master` and its console are not reached from outside."""
    for method in ("GET", "POST"):
        answer = proxy.raw(method, AUTH_DOMAIN, path)
        assert answer.status == 404 and answer.from_proxy, (method, answer.body)


@pytest.mark.parametrize(
    "path",
    [
        "/realms/openit/..;/master/",
        "/realms/openit/..;x=1/master/",
        "/realms/openit;a=b/account/",
        "/realms/master;x",
        "/admin/realms/openit;x/users",
        "/resources/..;/admin/master/console/",
        "/realms/openit/account%3Bx",
    ],
)
@pytest.mark.parametrize("port", [443, 8443])
def test_a_semicolon_in_an_auth_path_is_refused(proxy: Proxy, port: int, path: str) -> None:
    answer = proxy.raw("GET", AUTH_DOMAIN, path, port=port)
    assert answer.status == 400 and answer.from_proxy, answer.body


@pytest.mark.parametrize(
    "path",
    [
        "/realms/master/.well-known/openid-configuration",
        "/admin/master/console/",
        "/admin/realms/master",
        "/realms/openit/.well-known/openid-configuration",
        "/admin/openit/console/",
        "/health",
    ],
)
def test_the_second_listener_opens_every_path(proxy: Proxy, path: str) -> None:
    """Q94: for the server itself only (published on 127.0.0.1, test_compose_core.py)."""
    answer = proxy.raw("GET", AUTH_DOMAIN, path, port=8443)
    assert not answer.from_proxy, answer.body
    assert answer.status in (200, 302, 401, 404), answer.body


@pytest.mark.parametrize("path", ["/", "/admin", "/admin/", "/admin/master/console"])
def test_the_second_listeners_shortcuts_stay_on_it(client: httpx.Client, path: str) -> None:
    """Keycloak would send `/admin/` to port 443, where `master` is closed."""
    response = client.get(f"{MASTER}{path}")
    hops = 0
    while response.is_redirect and hops < 5:
        hops += 1
        target = response.url.join(response.headers["location"])
        assert (target.host, target.port) == (AUTH_DOMAIN, 8443), str(target)
        response = client.get(str(target))
    assert response.status_code == 200 and response.url.path == "/admin/master/console/"


# --- The account REST credential paths: a release gate (ruling R23) ------------------------

# `{id}` is the OTP credential. The four the carryover names, other version segments,
# and other spellings of them.
_CREDENTIAL_PATHS: Final = (
    "/realms/openit/account/credentials/{id}",
    "/realms/openit/account/credentials/{id}/",
    "/realms/openit/account/v1alpha1/credentials/{id}",
    "/realms/openit/account/v1alpha1/credentials/{id}/",
    "/realms/openit/account/v1/credentials/{id}",
    "/realms/openit/account/v9/credentials/{id}",
    "//realms/openit/account/credentials/{id}",
    "/realms/openit//account//credentials//{id}",
    "/realms/openit/%61ccount/credentials/{id}",
    "/realms/openit/account/%63redentials/{id}",
    "/realms/openit/account/v1alpha1/%63redentials/{id}",
    "/realms/openit/account%2Fcredentials/{id}",
    "/realms/openit/account/x/../credentials/{id}",
    "/realms/openit/account/./credentials/{id}",
    "/realms/openit/account/%2e/credentials/{id}",
    "/realms/openit/account/credentials;a=b/{id}",
    "/realms/openit/account;/credentials/{id}",
    "/realms/openit/account/credentials/{id};x",
)

_DELETE_INSIDE = """
import sys, urllib.request, urllib.error
token, path = sys.argv[1:3]
request = urllib.request.Request(
    'http://keycloak:8080' + path, method='DELETE',
    headers={'Authorization': 'Bearer ' + token, 'Accept': 'application/json'})
try:
    print(urllib.request.urlopen(request, timeout=10).status)
except urllib.error.HTTPError as error:
    print(error.code)
"""


def test_no_spelling_of_the_account_credential_delete_gets_through(
    running: Bundle, proxy: Proxy, client: httpx.Client, operator: Operator
) -> None:
    """ASVS 7.5.1: Keycloak removes an OTP credential there without re-authentication
    (test_keycloak_realm.py::test_account_rest_removes_otp_without_reauthentication)."""
    username, secret = _name("rest"), new_otp_secret()
    user_id = operator.patient(username, otp_secret=secret)
    token = account_token(client, username, secret)
    headers = (("Authorization", f"Bearer {token}"), ("Accept", "application/json"))
    stored = {c["type"]: c["id"] for c in operator.get(f"openit/users/{user_id}/credentials")}
    # The token works on this API through the proxy, and reading is allowed.
    listed = proxy.raw("GET", AUTH_DOMAIN, "/realms/openit/account/credentials", headers=headers)
    assert listed.status == 200, listed.body

    for template in _CREDENTIAL_PATHS:
        path = template.format(id=stored["otp"])
        for port in (443, 8443):
            answer = proxy.raw("DELETE", AUTH_DOMAIN, path, port=port, headers=headers)
            expected = 400 if ";" in path else 403
            assert answer.status == expected and answer.from_proxy, (port, path, answer.status)
    # Another case is another path: Keycloak has none there.
    upper = f"/realms/openit/ACCOUNT/credentials/{stored['otp']}"
    assert proxy.raw("DELETE", AUTH_DOMAIN, upper, headers=headers).status == 404
    assert operator.credential_types(user_id) == ["otp", "password"]

    # The control: the same request inside the network removes the credential.
    inside = running.python(
        "app", _DELETE_INSIDE, token, f"/realms/openit/account/credentials/{stored['otp']}"
    )
    assert inside.strip() == "204"
    assert operator.credential_types(user_id) == ["password"]


def test_other_deletes_of_the_account_console_still_work(
    proxy: Proxy, client: httpx.Client, operator: Operator
) -> None:
    """Signing out the other devices is a DELETE too."""
    username, secret = _name("devices"), new_otp_secret()
    operator.patient(username, otp_secret=secret)
    token = account_token(client, username, secret)
    headers = (("Authorization", f"Bearer {token}"), ("Accept", "application/json"))

    answer = proxy.raw("DELETE", AUTH_DOMAIN, "/realms/openit/account/sessions", headers=headers)

    assert answer.status == 204, answer.body


# --- Forwarded headers, logging, streaming ------------------------------------------------

_SPOOFED: Final = "203.0.113.9"


def test_the_client_cannot_name_its_own_address(proxy: Proxy, operator: Operator) -> None:
    """ASVS 4.1.3: what Keycloak records is what the proxy saw."""
    username = _name("spoof")
    user_id = operator.patient(username)
    with proxy.client() as browser:
        browser.headers.update(
            {
                "X-Forwarded-For": _SPOOFED,
                "X-Real-IP": _SPOOFED,
                "Forwarded": f"for={_SPOOFED}",
            }
        )
        start = browser.get(f"{APP}/auth/login")
        page = browser.get(start.headers["location"])
        submit(browser, page, "kc-form-login", {"username": username, "password": "x" * 20})

    events = operator.get(f"openit/events?type=LOGIN_ERROR&user={user_id}")
    assert events
    for event in events:
        assert event["ipAddress"] and _SPOOFED not in event["ipAddress"], event


def test_a_reply_arrives_as_it_is_spoken(client: httpx.Client, operator: Operator) -> None:
    """ADR 0008: the turn's events are not held back. The stand-in counselor speaks five
    pieces 0.2 s apart."""
    username = _name("stream")
    operator.patient(username)
    web_login(client, username)
    csrf = {"X-CSRF-Token": client.get(f"{APP}/auth/session").json()["csrf_token"]}
    created = client.post(f"{APP}/account/sessions", headers=csrf)
    assert created.status_code == 201, created.text

    arrived: list[tuple[str, float]] = []
    url = f"{APP}/account/sessions/{created.json()['id']}/turns"
    with client.stream("POST", url, json={"utterance": None}, headers=csrf) as response:
        assert response.status_code == 200, response.read()
        assert response.headers["content-type"].startswith("text/event-stream")
        for line in response.iter_lines():
            if line.startswith("event:"):
                arrived.append((line.split(":", 1)[1].strip(), time.monotonic()))

    tokens = [at for name, at in arrived if name == "token"]
    done = [at for name, at in arrived if name == "done"]
    assert len(tokens) >= 5 and len(done) == 1, arrived
    assert done[0] - tokens[0] > 0.6, arrived


def test_the_proxy_keeps_no_access_log(running: Bundle, proxy: Proxy) -> None:
    """Requirements §9: no addresses and no OIDC `code` or `state` in logs."""
    marker = f"openit-marker-{uuid4().hex}"
    for host, port, path in (
        (DOMAIN, 443, "/"),
        (DOMAIN, 443, "/metrics"),
        (DOMAIN, 80, "/"),
        (DOMAIN, 80, "/api"),
        (AUTH_DOMAIN, 443, "/realms/openit/.well-known/openid-configuration"),
        (AUTH_DOMAIN, 443, "/realms/master/"),
        (AUTH_DOMAIN, 8443, "/realms/master/"),
    ):
        proxy.raw("GET", host, f"{path}?code={marker}", port=port)

    logs = running.logs(["proxy"], tail=2000)

    assert marker not in logs and "GET /" not in logs, logs[-3000:]


# --- The consoles in a browser -------------------------------------------------------------

_ADMIN_CONSOLE: Final = f"{AUTH}/admin/openit/console/"
_BROWSER_TIMEOUT_MS: Final = 30_000


@pytest.fixture(scope="module")
def browsers(running: Bundle) -> Iterator[str]:
    """A browser server on the proxy's public network, where both names are the proxy's
    address and 443 and 8443 are its own ports."""
    networks = running.containers()["proxy"]["NetworkSettings"]["Networks"]
    address = networks[f"{running.project}_public"]["IPAddress"]
    hosts = {DOMAIN: address, AUTH_DOMAIN: address}
    with browser_server_on(f"{running.project}_public", hosts) as endpoint:
        yield endpoint


@asynccontextmanager
async def _page(endpoint: str) -> AsyncIterator[tuple[Page, list[Response]]]:
    """A Chromium page and every response it gets."""
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect(endpoint)
        try:
            context = await browser.new_context(
                ignore_https_errors=True, viewport={"width": 1400, "height": 1000}
            )
            context.set_default_timeout(_BROWSER_TIMEOUT_MS)
            page = await context.new_page()
            seen: list[Response] = []
            # A function of ours: Playwright cannot wrap a list's own `append`.
            page.on("response", lambda response: seen.append(response))
            yield page, seen
        finally:
            await browser.close()


async def _sign_in(page: Page, username: str) -> None:
    await page.fill("#username", username)
    await page.fill("#password", PASSWORD)
    await page.click("#kc-login")


def _refused(seen: list[Response]) -> list[str]:
    return [f"{r.status} {r.request.method} {r.url}" for r in seen if r.status >= 400]


async def _open(page: Page, test_id: str, path: str) -> None:
    """Click, and wait for the console to read `path`."""
    async with page.expect_response(lambda r: path in r.url):
        await page.get_by_test_id(test_id).click()


async def _open_user(page: Page, username: str) -> None:
    await _open(page, "nav-item-users", "/ui-ext/brute-force-user")
    await page.locator("tbody a", has_text=username).click()
    await expect(page.get_by_test_id("view-header")).to_contain_text(username)
    await page.wait_for_load_state("networkidle")


@pytest.mark.asyncio
async def test_an_openit_admin_works_in_the_console_from_outside(
    browsers: str, proxy: Proxy, operator: Operator
) -> None:
    """Q94: approval, unlocking and a temporary password on the public name. Whatever the
    console calls under /admin/ must be in the proxy's list."""
    admin, secret = _name("admin"), new_otp_secret()
    operator.make_user(admin, admin=True, otp_secret=secret)
    pending, locked = _name("pending"), _name("locked")
    pending_id = operator.make_user(pending)
    locked_id = operator.patient(locked)
    lock = f"openit/attack-detection/brute-force/users/{locked_id}"
    for _ in range(2):  # two failures within a second: locked for a minute
        with proxy.client() as client:
            start = client.get(f"{APP}/auth/login")
            form = client.get(start.headers["location"])
            submit(client, form, "kc-form-login", {"username": locked, "password": "x" * 20})
    assert operator.get(lock)["disabled"] is True

    async with _page(browsers) as (page, seen):
        await page.goto(_ADMIN_CONSOLE)
        await _sign_in(page, admin)
        await page.fill("#otp", totp(secret))
        await page.click("#kc-login")
        await expect(page.get_by_test_id("nav-item-users")).to_be_visible()

        # Unlock.
        await _open_user(page, locked)
        switch = page.get_by_test_id("user-locked-switch")
        await expect(switch).to_be_checked()
        async with page.expect_response(lambda r: r.request.method == "PUT") as saved:
            await switch.click(force=True)
        assert (await saved.value).status == 204
        assert operator.get(lock)["disabled"] is False

        # Approve.
        await _open_user(page, pending)
        await _open(page, "role-mapping-tab", f"/users/{pending_id}/role-mappings")
        await page.get_by_test_id("add-role-mapping-button").click()
        await _open(page, "roles-role", "/role-mappings/realm/available")
        row = page.get_by_role("dialog").locator("tbody tr", has_text="patient")
        await row.get_by_role("checkbox").check()
        async with page.expect_response(lambda r: r.request.method == "POST") as assigned:
            await page.get_by_test_id("assign").click()
        assert (await assigned.value).status == 204
        roles = operator.get(f"openit/users/{pending_id}/role-mappings/realm")
        assert "patient" in {role["name"] for role in roles}

        # A temporary password.
        await _open(page, "credentials", f"/users/{pending_id}/credentials")
        await page.get_by_test_id("resetPasswordBtn").click()
        for field in ("passwordField", "passwordConfirmationField"):
            await page.get_by_test_id(field).fill("one temporary passphrase")
        await page.get_by_test_id("confirm").click()
        warning = page.get_by_role("dialog").get_by_test_id("confirm")
        async with page.expect_response(lambda r: r.url.endswith("/reset-password")) as reset:
            await warning.click()
        assert (await reset.value).status == 204
        assert operator.get(f"openit/users/{pending_id}")["requiredActions"] == ["UPDATE_PASSWORD"]

        # The rest of the user's tabs and the menu. Not "Workflows": Keycloak itself
        # refuses an openit admin there.
        for tab, path in (
            ("user-sessions-tab", "/sessions"),
            ("user-groups-tab", "/groups"),
            ("user-consents-tab", "/consents"),
            ("identity-provider-links-tab", "/federated-identity"),
        ):
            await _open(page, tab, f"/users/{pending_id}{path}")
        await _open(page, "nav-item-groups", "/admin/realms/openit/groups")
        await _open(page, "nav-item-roles", "/admin/realms/openit/roles")
        await _open(page, "nav-item-user-federation", "/admin/realms/openit/components")
        await _open(page, "nav-item-realm-settings", "/admin/realms/openit/")
        await page.wait_for_load_state("networkidle")

    assert _refused(seen) == []
    called = {r.url for r in seen if f"{AUTH}/admin/" in r.url}
    assert f"{AUTH}/admin/serverinfo" in called, called


def _ends_with(path: str) -> Callable[[Response], bool]:
    return lambda response: response.url.endswith(path)


@pytest.mark.asyncio
async def test_a_patients_account_console_works_from_outside(
    browsers: str, operator: Operator
) -> None:
    username = _name("account")
    operator.patient(username)

    async with _page(browsers) as (page, seen):
        await page.goto(ACCOUNT_CONSOLE)
        await _sign_in(page, username)
        for path, read in (
            ("account-security/signing-in", "/account/credentials"),
            ("account-security/device-activity", "/account/sessions/devices"),
            ("applications", "/account/applications"),
        ):
            async with page.expect_response(_ends_with(read)):
                await page.goto(ACCOUNT_CONSOLE + path)
            await page.wait_for_load_state("networkidle")

    assert _refused(seen) == []


@pytest.mark.asyncio
async def test_the_master_console_works_on_the_second_listener(
    browsers: str, operator: Operator
) -> None:
    """Q94: as on the server itself, every address of the console and its calls is on
    8443; on 443 they would be refused."""
    username = _name("master")
    operator.make_user(username, realm="master", roles=("admin",))

    async with _page(browsers) as (page, seen):
        await page.goto(f"{MASTER}/admin/")
        await _sign_in(page, username)
        await _open(page, "nav-item-realms", "/admin/realms")
        await page.locator("a", has_text="openit").first.click()
        await _open(page, "nav-item-users", "/admin/realms/openit/ui-ext/brute-force-user")
        await page.wait_for_load_state("networkidle")

    assert _refused(seen) == []
    assert [r.url for r in seen if not r.url.startswith(f"{MASTER}/")] == []


# --- Limits by address -------------------------------------------------------------------

_LOGIN: Final = "/realms/openit/login-actions/authenticate"
_REGISTRATIONS: Final = "/realms/openit/protocol/openid-connect/registrations"
_TOKEN: Final = "/realms/openit/protocol/openid-connect/token"


def _statuses(proxy: Proxy, path: str, times: int, *, port: int = 443) -> list[int]:
    return [proxy.raw("POST", AUTH_DOMAIN, path, port=port, body=b"").status for _ in range(times)]


def test_off_limits_nothing(proxy: Proxy) -> None:
    for path in (_LOGIN, _REGISTRATIONS, _TOKEN):
        assert 429 not in _statuses(proxy, path, 40), path


@pytest.fixture(scope="module")
def limited(running: Bundle) -> Iterator[Proxy]:
    """The same install with limits `on`: one every 10 s and 3 more at once. Keep the
    tests that use it last."""
    running.write_env(
        {
            **running.values,
            "OPENIT_ADDRESS_LIMITS": "on",
            "OPENIT_PROXY_LIMIT_PER_MINUTE": "6",
            "OPENIT_PROXY_LIMIT_BURST": "3",
        }
    )
    try:
        running.up("--force-recreate", "app", "proxy")
        yield Proxy(running)
    finally:
        running.write_env(running.values)


def test_on_limits_login_registration_and_token_by_address(running: Bundle, limited: Proxy) -> None:
    """ASVS 2.4.1, 6.1.1, 6.3.1 (ruling R22)."""
    logins = _statuses(limited, _LOGIN, 8)
    assert 429 not in logins[:4] and logins[4:] == [429] * 4, logins
    # Registration counts with the logins, and so does any spelling of either.
    for path in (
        _REGISTRATIONS,
        "/realms/openit/login-actions/registration",
        "/realms/openit/login-actions/%72egistration",
        "//realms/openit/login-actions/authenticate",
    ):
        assert _statuses(limited, path, 1) == [429], path

    # The token endpoint has a count of its own.
    tokens = _statuses(limited, _TOKEN, 8)
    assert 429 not in tokens[:4] and tokens[4:] == [429] * 4, tokens
    assert _statuses(limited, f"{_TOKEN}/introspect", 1) == [429]

    # Nothing else is limited, and neither is the server's own listener.
    for _ in range(12):
        discovery = limited.raw(
            "GET", AUTH_DOMAIN, "/realms/openit/.well-known/openid-configuration"
        )
        assert discovery.status == 200
    assert 429 not in _statuses(limited, _LOGIN, 8, port=8443)
    # A refusal leaves no address in the log (`limit_req_log_level info`).
    assert "limiting requests" not in running.logs(["proxy"], tail=2000)


# From a container on the public network, so with an address of its own.
_FROM_ELSEWHERE = """
import http.client, json, socket, ssl, sys
address, name, times = sys.argv[1], sys.argv[2], int(sys.argv[3])
context = ssl._create_unverified_context()
statuses = []
for number in range(times):
    connection = http.client.HTTPConnection(address, 443, timeout=10)
    connection.sock = context.wrap_socket(
        socket.create_connection((address, 443), timeout=10), server_hostname=name)
    headers = {'Host': name, 'X-Forwarded-For': f'198.51.100.{number}'}
    connection.request('GET', '/auth/login', headers=headers)
    statuses.append(connection.getresponse().status)
    connection.close()
print(json.dumps(statuses))
"""


def test_the_app_limits_each_client_by_its_own_address(running: Bundle, limited: Proxy) -> None:
    """The app's login limit (30 a minute) is per client address. One client using it up
    does not stop another, and naming other addresses does not help it."""
    networks = running.containers()["proxy"]["NetworkSettings"]["Networks"]
    address = networks[f"{running.project}_public"]["IPAddress"]
    command = ["docker", "run", "--rm", "--network", f"{running.project}_public"]
    command += [running.app_image, "python3", "-I", "-c", _FROM_ELSEWHERE, address, DOMAIN, "33"]
    other = subprocess.run(command, capture_output=True, text=True, timeout=120, check=True)

    statuses = json.loads(other.stdout)
    assert statuses == [302] * 30 + [429] * 3, statuses
    # The test host is another address.
    assert limited.raw("GET", DOMAIN, "/auth/login").status == 302
