"""The bundle's proxy (phase 7 part 2 design §6, §7; carryover "Proxy", "Rate limits at
the proxy"; requirements Q91-Q94; release gate: ruling R23).

One install with limits by address `off`, then, last in the file, the same install with
them `on`. Requests go to the published loopback ports under the real names
(proxy_support.py). An answer "from the proxy" is nginx's own; no service saw the request.
"""

import json
import re
import shutil
import socket
import ssl
import subprocess
import time
from collections.abc import AsyncIterator, Callable, Iterator, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from playwright.async_api import Page, Response, async_playwright, expect

from tests.deploy.compose_support import AUTH_DOMAIN, DOMAIN, Bundle, _certificate, bundle
from tests.deploy.proxy_support import (
    ACCOUNT_CONSOLE,
    ADMIN_CONSOLE,
    APP,
    AUTH,
    MASTER,
    NGINX_PAGE,
    PASSED,
    REALM_URL,
    Answer,
    Operator,
    Proxy,
    Watch,
    account_token,
    browsers_on,
    exchange,
    page_approve,
    page_open,
    page_open_user,
    page_sign_in,
    submit,
    watching,
    web_login,
)
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import FRAMED_ANCESTORS, new_otp_secret, totp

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
    assert exchange(proxy, DOMAIN, 443, b"GET / HTTP/1.1\r\nHost: other.test\r\n\r\n") == ([], True)


# --- Headers -----------------------------------------------------------------------------


# The policy of an answer nginx makes itself.
_OWN_POLICY: Final = "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"


# Keycloak's pages its consoles frame, which it sends without `frame-ancestors`.
_FRAMED_PAGE: Final = re.compile(
    r"^/realms/[^/]+/protocol/openid-connect/(login-status-iframe|3p-cookies/step[12])\.html$"
)


def _assert_security_headers(answer: Answer, *, hsts: bool = True, path: str = "") -> None:
    """Exactly one of each, whoever made the answer (ASVS 3.4.1, 3.4.4, 3.4.6). An
    upstream's own policy is its own: only nginx's is checked by value. Keycloak's framed
    pages also get the proxy's `frame-ancestors 'self'`, as a second policy."""
    assert answer.all("Strict-Transport-Security") == ([HSTS] if hsts else [])
    assert answer.all("X-Content-Type-Options") == ["nosniff"], answer.headers
    policies = answer.all("Content-Security-Policy")
    if _FRAMED_PAGE.match(path):
        assert len(policies) == 2 and policies[1] == FRAMED_ANCESTORS, answer.headers
        assert "frame-ancestors" not in policies[0], answer.headers
        policies = policies[:1]
    assert len(policies) == 1, answer.headers
    if answer.from_proxy:
        assert policies == [_OWN_POLICY]
    assert answer.all("Server") == ["nginx"]


@pytest.mark.parametrize(
    ("method", "host", "port", "path", "status"),
    [
        ("GET", DOMAIN, 443, "/", 200),
        ("GET", DOMAIN, 443, "/account/session", 401),
        ("GET", DOMAIN, 443, "/no-such-path", 404),
        ("GET", DOMAIN, 443, "/metrics", 404),  # the proxy's own answer
        ("PUT", DOMAIN, 443, "/", 405),  # the proxy's own
        ("TRACE", DOMAIN, 443, "/", 405),  # the proxy's own
        ("GET", DOMAIN, 443, "/metrics%0A", 400),  # the proxy's own
        ("GET", AUTH_DOMAIN, 443, "/realms/openit/.well-known/openid-configuration", 200),
        ("GET", AUTH_DOMAIN, 443, "/realms/openit/protocol/openid-connect/certs", 200),
        ("GET", AUTH_DOMAIN, 443, "/realms/openit/account/", 200),
        (
            "GET",
            AUTH_DOMAIN,
            443,
            "/realms/openit/protocol/openid-connect/3p-cookies/step1.html",
            200,
        ),
        (
            "GET",
            AUTH_DOMAIN,
            443,
            "/realms/openit/protocol/openid-connect/login-status-iframe.html",
            200,
        ),
        ("GET", AUTH_DOMAIN, 443, "/admin/openit/console/", 200),
        ("GET", AUTH_DOMAIN, 443, "/admin/realms/openit/users", 401),
        ("GET", AUTH_DOMAIN, 443, "/realms/openit/no-such-path", 404),
        ("GET", AUTH_DOMAIN, 443, "/realms/master/", 404),  # the proxy's own
        ("GET", AUTH_DOMAIN, 443, "/realms/openit/;", 400),  # the proxy's own
        ("DELETE", AUTH_DOMAIN, 443, "/realms/openit/account/credentials/x", 403),
        ("GET", AUTH_DOMAIN, 8443, "/realms/master/.well-known/openid-configuration", 200),
        ("GET", AUTH_DOMAIN, 8443, "/admin/", 302),  # the proxy's own
        (
            "GET",
            AUTH_DOMAIN,
            8443,
            "/realms/master/protocol/openid-connect/3p-cookies/step2.html",
            200,
        ),
    ],
)
def test_every_answer_carries_one_of_each_security_header(
    proxy: Proxy, method: str, host: str, port: int, path: str, status: int
) -> None:
    """Keycloak and the app send their own; the proxy adds what an answer lacks.
    Keycloak's framed pages (step1.html, login-status-iframe.html) send a policy without
    `frame-ancestors` and keep it; the proxy adds `frame-ancestors 'self'` beside it."""
    answer = proxy.raw(method, host, path, port=port)

    assert answer.status == status, answer.body
    _assert_security_headers(answer, path=path)


@pytest.mark.parametrize(
    ("method", "host", "path", "status"),
    [("GET", DOMAIN, "/", 308), ("GET", DOMAIN, "/api", 403), ("GET", AUTH_DOMAIN, "/", 403)],
)
def test_the_plain_http_answers_carry_them_too(
    proxy: Proxy, method: str, host: str, path: str, status: int
) -> None:
    answer = proxy.raw(method, host, path, port=80)

    assert answer.status == status
    _assert_security_headers(answer, hsts=False)


def test_a_large_bodys_refusal_carries_them(client: httpx.Client) -> None:
    refused = client.post(f"{APP}/api/v1/sessions", content=b"x" * (64 * 1024 + 1))

    assert refused.status_code == 413
    assert refused.headers.get_list("content-security-policy") == [_OWN_POLICY]
    assert refused.headers.get_list("x-content-type-options") == ["nosniff"]


def test_a_static_file_of_keycloak_carries_them(proxy: Proxy) -> None:
    page = proxy.raw("GET", AUTH_DOMAIN, "/realms/openit/account/").body.decode()
    asset = re.search(r'"(/resources/[^"]+\.(?:js|css))"', page)
    assert asset is not None, page

    answer = proxy.raw("GET", AUTH_DOMAIN, asset[1])

    assert answer.status == 200
    _assert_security_headers(answer)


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


# --- The ACME challenge on port 80 (design 2026-12-01-tls-renewal) ---------------------

_CHALLENGE: Final = "/.well-known/acme-challenge/"
_TOKEN_NAME: Final = "token-abc_123"


@pytest.fixture(scope="module")
def challenge(running: Bundle) -> Iterator[Path]:
    """The folder certbot's --webroot writes in, with a challenge file and symbolic links
    to a file every user of the proxy's container may read, outside the folder (an
    absolute one and a relative one). Removed again afterwards."""
    webroot = Path(running.values["OPENIT_ACME_WEBROOT"])
    folder = webroot / ".well-known" / "acme-challenge"
    folder.mkdir(parents=True)
    for made in (folder.parent, folder):
        made.chmod(0o755)
    token = folder / _TOKEN_NAME
    token.write_bytes(f"{_TOKEN_NAME}.{uuid4().hex}".encode())
    token.chmod(0o644)
    (folder / "absolute").symlink_to("/etc/passwd")
    (folder / "relative").symlink_to("../../../../../../etc/passwd")
    try:
        yield folder
    finally:
        shutil.rmtree(folder.parent)


@pytest.mark.parametrize("host", [DOMAIN, AUTH_DOMAIN])
def test_a_challenge_file_comes_back_on_port_80(proxy: Proxy, challenge: Path, host: str) -> None:
    path = f"{_CHALLENGE}{_TOKEN_NAME}"

    answer = proxy.raw("GET", host, path, port=80)

    assert answer.status == 200, answer.body
    assert answer.body == (challenge / _TOKEN_NAME).read_bytes()
    assert answer.all("Content-Type") == ["text/plain"]
    assert not answer.all("Location")
    _assert_security_headers(answer, hsts=False)
    assert answer.all("Content-Security-Policy") == [_OWN_POLICY]
    head = proxy.raw("HEAD", host, path, port=80)
    assert (head.status, head.body) == (200, b"")


def test_a_challenge_file_is_no_answer_for_a_host_of_no_server(
    proxy: Proxy, challenge: Path
) -> None:
    with pytest.raises(ConnectionError):
        proxy.raw("GET", "other.test", f"{_CHALLENGE}{_TOKEN_NAME}", port=80)


@pytest.mark.parametrize("host", [DOMAIN, AUTH_DOMAIN])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", f"{_CHALLENGE}../../etc/passwd"),
        ("GET", f"{_CHALLENGE}../../../etc/passwd"),
        ("GET", f"{_CHALLENGE}..%2f..%2fetc%2fpasswd"),
        ("GET", f"{_CHALLENGE}%2e%2e%2f%2e%2e%2fetc%2fpasswd"),
        ("GET", f"{_CHALLENGE}%2e%2e%2f%2e%2e%2f%2e%2e%2fetc%2fpasswd"),
        ("GET", f"{_CHALLENGE}%2e%2e/%2e%2e/etc/nginx/certs/tls.crt"),
        ("GET", f"{_CHALLENGE}absolute"),
        ("GET", f"{_CHALLENGE}relative"),
        ("GET", _CHALLENGE),
        ("GET", _CHALLENGE.rstrip("/")),
        ("GET", "/.well-known/"),
        ("GET", f"{_CHALLENGE}{_TOKEN_NAME}/"),
        ("GET", f"{_CHALLENGE}{_TOKEN_NAME}.txt"),
        ("GET", f"{_CHALLENGE}missing"),
        ("POST", f"{_CHALLENGE}{_TOKEN_NAME}"),
        ("PUT", f"{_CHALLENGE}{_TOKEN_NAME}"),
        ("DELETE", f"{_CHALLENGE}{_TOKEN_NAME}"),
        ("OPTIONS", f"{_CHALLENGE}{_TOKEN_NAME}"),
    ],
)
def test_nothing_else_comes_from_the_challenge_folder(
    proxy: Proxy, challenge: Path, host: str, method: str, path: str
) -> None:
    """No path out of the folder (`..`, encoded or not, a symbolic link), no listing of
    it, no other method: nginx refuses by itself."""
    answer = proxy.raw(method, host, path, port=80)

    assert answer.status in (400, 403, 404) and answer.from_proxy, (answer.status, answer.body)
    assert b"root:" not in answer.body and b"CERTIFICATE" not in answer.body
    assert _TOKEN_NAME.encode() not in answer.body
    assert not answer.all("Location")


def test_the_challenge_leaves_nothing_in_the_log(
    running: Bundle, proxy: Proxy, challenge: Path
) -> None:
    """Requirements §9: a refused link or a missing file would be an error line naming the
    client's address and the request."""
    marker = f"openit-marker-{uuid4().hex}"
    for name in ("absolute", "relative", marker, _TOKEN_NAME):
        proxy.raw("GET", DOMAIN, f"{_CHALLENGE}{name}", port=80)

    logs = running.logs(["proxy"], tail=2000)

    assert marker not in logs and "acme-challenge" not in logs, logs[-3000:]


# --- A new certificate, by a reload ----------------------------------------------------


def _served(proxy: Proxy, host: str, port: int = 443) -> bytes:
    """The certificate the proxy presents for `host` on `port`, DER."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    with (
        socket.create_connection(("127.0.0.1", proxy.ports[port]), timeout=10) as plain,
        context.wrap_socket(plain, server_hostname=host) as secured,
    ):
        served = secured.getpeercert(binary_form=True)
    assert served is not None
    return served


def _der(certificate: bytes) -> bytes:
    return x509.load_pem_x509_certificate(certificate).public_bytes(Encoding.DER)


def _put(folder: Path, files: dict[str, bytes]) -> None:
    """As a renewal does: each file written beside the old one, then renamed over it."""
    for name, data in files.items():
        beside = folder / f".{name}.new"
        beside.write_bytes(data)
        beside.chmod(0o600 if name == "tls.key" else 0o644)
        beside.replace(folder / name)


def _reload_until_served(running: Bundle, proxy: Proxy, certificate: bytes) -> None:
    """`nginx -s reload` in the running container; then new connections, until they get
    `certificate` (the old workers finish theirs first)."""
    running.exec("proxy", "nginx", "-s", "reload")
    deadline = time.monotonic() + 30
    while _served(proxy, DOMAIN) != certificate:
        assert time.monotonic() < deadline, running.logs(["proxy"])
        time.sleep(0.2)


def test_a_certificate_replaced_in_the_folder_is_served_after_a_reload(
    running: Bundle, proxy: Proxy, tmp_path: Path
) -> None:
    """Design 2026-12-01-tls-renewal, goal 2: the files of the mounted folder replaced and
    nginx told to reload; the same container presents the new certificate on every
    listener. Put back the same way afterwards."""
    folder = Path(running.values["OPENIT_TLS_DIR"])
    first = {name: (folder / name).read_bytes() for name in ("tls.crt", "tls.key")}
    before = running.containers()["proxy"]
    assert _served(proxy, DOMAIN) == _der(first["tls.crt"])
    _certificate(tmp_path)
    second = {name: (tmp_path / name).read_bytes() for name in ("tls.crt", "tls.key")}
    assert _der(second["tls.crt"]) != _der(first["tls.crt"])

    try:
        _put(folder, second)
        _reload_until_served(running, proxy, _der(second["tls.crt"]))

        for host, port in ((DOMAIN, 443), (AUTH_DOMAIN, 443), (AUTH_DOMAIN, 8443)):
            assert _served(proxy, host, port) == _der(second["tls.crt"]), (host, port)
        after = running.containers()["proxy"]
        assert after["Id"] == before["Id"]
        assert after["State"]["StartedAt"] == before["State"]["StartedAt"]
        assert after["State"]["Running"] is True
    finally:
        _put(folder, first)
        _reload_until_served(running, proxy, _der(first["tls.crt"]))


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


# A control character, as nginx decodes it. Starlette's route patterns end in "$", which
# matches before a trailing newline: "/metrics\n" is no location of ours and is the
# app's "/metrics".
_CONTROL_PATHS: Final = (
    "/metrics%0A",
    "/metrics%0a",
    "/%6Detrics%0A",
    "//metrics%0A",
    "/x/../metrics%0A",
    "/readyz%0A",
    "/readyz%0a",
    "/%72eadyz%0A",
    "/x/../readyz%0a",
    "/metrics%0D%0A",
    "/metrics%09",
    "/metrics%7F",
    "/metrics%00",
    "/readyz%09",
    "/readyz%7F",
    "/readyz%00",
    "/healthz%0A",
    "/api/v1/sessions%0A",
)


def _assert_nothing_of_the_inside(body: bytes) -> None:
    assert b"http_requests" not in body and b"python_info" not in body, body[:300]
    assert b"checks" not in body, body[:300]


@pytest.mark.parametrize("path", _CONTROL_PATHS)
def test_a_control_character_in_a_path_is_refused(proxy: Proxy, path: str) -> None:
    """ASVS 13.4.5."""
    answer = proxy.raw("GET", DOMAIN, path)

    _assert_nothing_of_the_inside(answer.body)
    assert answer.status == 400 and answer.from_proxy, (answer.status, answer.body[:300])


@pytest.mark.parametrize("path", _CONTROL_PATHS)
def test_a_control_character_is_refused_over_http_2(
    proxy: Proxy, tmp_path: Path, path: str
) -> None:
    curl = shutil.which("curl")
    if curl is None:
        pytest.skip("curl is needed to speak HTTP/2")
    body = tmp_path / "body"
    port = proxy.ports[443]
    command = [curl, "--silent", "--http2", "--path-as-is", "--max-time", "30"]
    command += ["--cacert", str(proxy.certificate), "--resolve", f"{DOMAIN}:{port}:127.0.0.1"]
    command += ["--output", str(body), "--write-out", "%{http_version} %{http_code}"]
    result = subprocess.run(
        [*command, f"https://{DOMAIN}:{port}{path}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )

    _assert_nothing_of_the_inside(body.read_bytes())
    assert result.stdout == "2 400"


@pytest.mark.parametrize(
    "path",
    [
        "/realms/openit/protocol/openid-connect/token%0A",
        "/realms/master%0A",
        "/realms/openit/login-actions%0A/authenticate",
        "/admin/realms/openit%0A",
        "/.well-known/oauth-authorization-server/realms/master%0A",
        "/realms/openit/%7F",
        "/resources/%09",
    ],
)
@pytest.mark.parametrize("port", [443, 8443])
def test_a_control_character_in_an_auth_path_is_refused(proxy: Proxy, port: int, path: str) -> None:
    answer = proxy.raw("GET", AUTH_DOMAIN, path, port=port)
    assert answer.status == 400 and answer.from_proxy, answer.body[:300]


# "한글" as a browser sends it: its UTF-8 bytes, three of them in 0x80-0x9F, which a wider
# idea of a control character would take for one.
_KOREAN: Final = "%ED%95%9C%EA%B8%80"


@pytest.mark.parametrize(
    ("host", "port", "path", "status"),
    [
        # The app's screen for any session id, and its API, which asks for a token.
        (DOMAIN, 443, f"/sessions/{_KOREAN}", 200),
        (DOMAIN, 443, f"/api/v1/sessions?q={_KOREAN}", 401),
        (DOMAIN, 443, f"/sessions/{_KOREAN}?q={_KOREAN}", 200),
        # Keycloak has no such page and no such client.
        (AUTH_DOMAIN, 443, f"/realms/openit/{_KOREAN}", 404),
        (AUTH_DOMAIN, 443, f"/realms/openit/protocol/openid-connect/auth?client_id={_KOREAN}", 400),
        (AUTH_DOMAIN, 8443, f"/realms/openit/{_KOREAN}", 404),
        (
            AUTH_DOMAIN,
            8443,
            f"/realms/master/protocol/openid-connect/auth?client_id={_KOREAN}",
            400,
        ),
    ],
)
def test_korean_text_is_not_taken_for_a_control_character(
    proxy: Proxy, host: str, port: int, path: str, status: int
) -> None:
    """The control-character rule looks at the decoded path, where Korean is bytes above
    0x7F. The service behind answers, not the proxy."""
    answer = proxy.raw("GET", host, path, port=port)

    assert answer.status == status and not answer.from_proxy, (answer.status, answer.body[:300])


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
    "/realms/openit/account/credentials/{id}%0A",
    "/realms/openit/account%0A/credentials/{id}",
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
            expected = 400 if ";" in path or "%0A" in path else 403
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


def test_the_client_cannot_name_its_own_address(
    running: Bundle, proxy: Proxy, operator: Operator
) -> None:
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
    networks = running.containers()["proxy"]["NetworkSettings"]["Networks"]
    proxy_address = networks[f"{running.project}_edge"]["IPAddress"]
    for event in events:
        assert _SPOOFED not in event["ipAddress"], event
        # Keycloak does take the proxy's word for the client.
        assert event["ipAddress"] and event["ipAddress"] != proxy_address, event


_TOKEN_INSIDE = """
import sys, urllib.parse, urllib.request, urllib.error
data = urllib.parse.urlencode(
    {'grant_type': 'client_credentials', 'client_id': 'openit-web', 'client_secret': 'wrong'})
request = urllib.request.Request(
    'http://keycloak:8080/realms/openit/protocol/openid-connect/token',
    data=data.encode(), headers={'X-Forwarded-For': sys.argv[1]})
try:
    print(urllib.request.urlopen(request, timeout=10).status)
except urllib.error.HTTPError as error:
    print(error.code)
"""


def test_keycloak_believes_forwarded_headers_from_the_proxy_alone(
    running: Bundle, operator: Operator
) -> None:
    """Another service on the inside cannot name a client address."""
    assert running.python("app", _TOKEN_INSIDE, _SPOOFED).strip() == "401"

    events = operator.get("openit/events?type=CLIENT_LOGIN_ERROR&client=openit-web")
    assert events
    addresses = {
        network["IPAddress"]
        for network in running.containers()["app"]["NetworkSettings"]["Networks"].values()
    }
    assert events[0]["ipAddress"] in addresses, events[0]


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


_BROKEN_REQUESTS: Final = (
    # A request line nginx cannot read.
    b"G@T /{marker} HTTP/1.1\r\nHost: {host}\r\n\r\n",
    # A request line longer than nginx's buffers (414).
    b"GET /{marker}" + b"a" * 9000 + b" HTTP/1.1\r\nHost: {host}\r\n\r\n",
    # A header longer than nginx's buffers (400).
    b"GET /{marker} HTTP/1.1\r\nHost: {host}\r\nX-Big: " + b"b" * 9000 + b"\r\n\r\n",
    # A Host that is no name.
    b"GET /{marker} HTTP/1.1\r\nHost: bad/host\r\n\r\n",
)


@pytest.mark.parametrize("port", [443, 8443])
def test_a_request_nginx_cannot_read_leaves_nothing_in_the_log(
    running: Bundle, proxy: Proxy, port: int
) -> None:
    """Requirements §9: refused before any of the server's own directives ran, a request
    must not have nginx log a line naming the client (an unset variable would)."""
    before = set(running.logs(["proxy"], tail=5000).splitlines())
    marker = f"openit-marker-{uuid4().hex}"
    statuses = []
    for template in _BROKEN_REQUESTS:
        request = template.replace(b"{marker}", marker.encode()).replace(
            b"{host}", AUTH_DOMAIN.encode()
        )
        answers, closed = exchange(proxy, AUTH_DOMAIN, port, request)
        statuses += [(answer.status, answer.from_proxy, closed) for answer in answers]
    assert statuses == [(400, True, True), (414, True, True), (400, True, True), (400, True, True)]

    new = [line for line in running.logs(["proxy"], tail=5000).splitlines() if line not in before]
    assert not [line for line in new if "client:" in line or marker in line], new
    assert "uninitialized" not in "\n".join(new), new


# --- Request smuggling (ASVS 4.2.1) --------------------------------------------------------

# nginx is the only one that reads the client's framing: it takes the whole body first
# (`proxy_request_buffering on`, forwarded.conf) and sends the service a request of its
# own, HTTP/1.1 with a `Content-Length`, on a connection it keeps for later requests
# (`keepalive` in each upstream). So what nginx cannot read must stop at nginx, and what
# it reads must reach the service framed by nginx alone.

# A request with a body that each host passes on.
_POSTED: Final = {
    DOMAIN: "/api/v1/sessions",
    AUTH_DOMAIN: "/realms/openit/protocol/openid-connect/token",
}
_LISTENERS: Final = ((DOMAIN, 443), (AUTH_DOMAIN, 443), (AUTH_DOMAIN, 8443))


def _request(
    host: str, target: str, headers: Sequence[str], body: bytes, version: str = "1.1"
) -> bytes:
    lines = [f"POST {target} HTTP/{version}", f"Host: {host}", *headers, "Connection: close"]
    return ("\r\n".join(lines) + "\r\n\r\n").encode() + body


def _inner(host: str, mark: str) -> bytes:
    """A whole request, for a service to find in a body nginx did not read as nginx did."""
    return f"GET {PASSED[host]}?m={mark} HTTP/1.1\r\nHost: {host}\r\n\r\n".encode()


def _chunk(data: bytes) -> bytes:
    return f"{len(data):x}\r\n".encode() + data + b"\r\n0\r\n\r\n"


def _length(body: bytes) -> str:
    return f"Content-Length: {len(body)}"


# Each refused request: its headers and body for a request `inner` hidden in it, and the
# status. 400 for a framing nginx cannot read; 501 for a coding it does not know.
_REFUSED: Final[dict[str, tuple[Callable[[bytes], tuple[list[str], bytes]], int]]] = {
    # CL.TE: a service that takes the length would read the inner request as the next one.
    "length then chunked": (
        lambda inner: (
            [_length(b"0\r\n\r\n" + inner), "Transfer-Encoding: chunked"],
            b"0\r\n\r\n" + inner,
        ),
        400,
    ),
    # TE.CL: one that takes the length reads 4 bytes and then the rest as a request.
    "chunked then length": (
        lambda inner: (["Transfer-Encoding: chunked", "Content-Length: 4"], _chunk(inner)),
        400,
    ),
    "two lengths": (lambda inner: (["Content-Length: 0", _length(inner)], inner), 400),
    "the same length twice": (lambda inner: ([_length(inner), _length(inner)], inner), 400),
    "a list of lengths": (
        lambda inner: ([f"Content-Length: {len(inner)}, {len(inner)}"], inner),
        400,
    ),
    "a signed length": (lambda inner: ([f"Content-Length: +{len(inner)}"], inner), 400),
    "chunked twice": (
        lambda inner: (["Transfer-Encoding: chunked"] * 2, _chunk(inner)),
        400,
    ),
    "chunked behind identity": (
        lambda inner: (["Transfer-Encoding: identity, chunked"], _chunk(inner)),
        501,
    ),
    "identity behind chunked": (
        lambda inner: (["Transfer-Encoding: chunked, identity"], _chunk(inner)),
        501,
    ),
    "identity": (lambda inner: (["Transfer-Encoding: identity"], inner), 501),
    "xchunked": (lambda inner: (["Transfer-Encoding: xchunked"], _chunk(inner)), 501),
    "a tab before chunked": (lambda inner: (["Transfer-Encoding:\tchunked"], _chunk(inner)), 501),
    "a space before the colon": (
        lambda inner: (["Transfer-Encoding : chunked"], _chunk(inner)),
        400,
    ),
    "chunked on a folded line": (
        lambda inner: (["X-Folded: x", " Transfer-Encoding: chunked"], _chunk(inner)),
        400,
    ),
    # Malformed chunk sizes and chunks.
    "a size that is no number": (
        lambda inner: (["Transfer-Encoding: chunked"], b"zz\r\n" + inner + b"\r\n0\r\n\r\n"),
        400,
    ),
    "a negative size": (
        lambda inner: (
            ["Transfer-Encoding: chunked"],
            f"-{len(inner):x}\r\n".encode() + inner + b"\r\n0\r\n\r\n",
        ),
        400,
    ),
    "a size with 0x": (
        lambda inner: (
            ["Transfer-Encoding: chunked"],
            f"0x{len(inner):x}\r\n".encode() + inner + b"\r\n0\r\n\r\n",
        ),
        400,
    ),
    "a size past 64 bits": (
        lambda inner: (
            ["Transfer-Encoding: chunked"],
            b"1" + b"0" * 16 + b"3\r\n" + inner + b"\r\n0\r\n\r\n",
        ),
        400,
    ),
    "a chunk longer than its size": (
        lambda inner: (["Transfer-Encoding: chunked"], b"3\r\n" + inner + b"\r\n0\r\n\r\n"),
        400,
    ),
    "lines ended by LF alone": (
        lambda inner: (
            ["Transfer-Encoding: chunked"],
            f"{len(inner):x}\n".encode() + inner + b"\n0\n\n",
        ),
        400,
    ),
}


@pytest.mark.parametrize("case", list(_REFUSED))
@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_a_request_of_unclear_length_is_refused_by_the_proxy(
    running: Bundle, proxy: Proxy, host: str, port: int, case: str
) -> None:
    """ASVS 4.2.1: conflicting `Content-Length` and `Transfer-Encoding`, two lengths, an
    unknown or hidden coding and a malformed chunked body. nginx answers by itself, closes
    the connection, and the service behind sees neither the request nor the one inside."""
    build, status = _REFUSED[case]
    with watching(running, proxy, host, port) as watch:
        headers, body = build(_inner(host, f"{watch.marker}-inner"))
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        answers, closed = exchange(proxy, host, port, _request(host, target, headers, body))

    assert [(a.status, a.from_proxy) for a in answers] == [(status, True)], answers
    assert closed
    assert f"{watch.marker}-outer" not in watch.sent, watch.sent
    assert f"{watch.marker}-inner" not in watch.sent, watch.sent


@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_transfer_encoding_in_an_http_1_0_request_is_refused(
    running: Bundle, proxy: Proxy, host: str, port: int
) -> None:
    """HTTP/1.0 has no chunked coding: a service could take the length instead."""
    with watching(running, proxy, host, port) as watch:
        inner = _inner(host, f"{watch.marker}-inner")
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        headers = ["Transfer-Encoding: chunked"]
        request = _request(host, target, headers, _chunk(inner), version="1.0")
        answers, closed = exchange(proxy, host, port, request)

    assert [(a.status, a.from_proxy) for a in answers] == [(400, True)], answers
    assert closed
    assert f"{watch.marker}-outer" not in watch.sent, watch.sent
    assert f"{watch.marker}-inner" not in watch.sent, watch.sent


# Chunked bodies nginx reads, as RFC 9112 has them or as nginx tolerates them: the
# coding's header and the body; the decoded body is the inner request.
_READ: Final[dict[str, Callable[[bytes], tuple[str, bytes]]]] = {
    "chunked": lambda inner: ("chunked", _chunk(inner)),
    "spaces around chunked": lambda inner: ("  chunked  ", _chunk(inner)),
    "chunked in capitals": lambda inner: ("CHUNKED", _chunk(inner)),
    "a chunk extension": lambda inner: (
        "chunked",
        f"{len(inner):x};x=y\r\n".encode() + inner + b"\r\n0\r\n\r\n",
    ),
    # Not in RFC 9112's grammar, which allows whitespace before a ";" only.
    "a space after the size": lambda inner: (
        "chunked",
        f"{len(inner):x} \r\n".encode() + inner + b"\r\n0\r\n\r\n",
    ),
    "a trailer field": lambda inner: (
        "chunked",
        _chunk(inner)[:-2] + b"Content-Length: 0\r\nTransfer-Encoding: chunked\r\n\r\n",
    ),
    "two chunks": lambda inner: (
        "chunked",
        f"{len(inner[:5]):x}\r\n".encode() + inner[:5] + b"\r\n" + _chunk(inner[5:]),
    ),
}


@pytest.mark.parametrize("case", list(_READ))
@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_a_chunked_body_reaches_the_service_with_nginxs_own_length(
    running: Bundle, proxy: Proxy, host: str, port: int, case: str
) -> None:
    """The service gets HTTP/1.1 with a `Content-Length` of the decoded body, no
    `Transfer-Encoding` and no trailer: a request inside the body stays body."""
    with watching(running, proxy, host, port) as watch:
        inner = _inner(host, f"{watch.marker}-inner")
        coding, body = _READ[case](inner)
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        headers = [f"Transfer-Encoding: {coding}"]
        answers, closed = exchange(proxy, host, port, _request(host, target, headers, body))

    assert [a.from_proxy for a in answers] == [False], answers
    assert closed
    _assert_framed_by_nginx(watch, inner)


def _assert_framed_by_nginx(watch: Watch, inner: bytes) -> None:
    """The service got the outer request as HTTP/1.1 with one `Content-Length`, of the
    decoded body, no `Transfer-Encoding`, and that body, `inner`; `inner` came once, so as
    that body and not as a request of its own."""
    line, forwarded, received = watch.request(f"{watch.marker}-outer")
    assert line.endswith(" HTTP/1.1")
    names = [header.split(":", 1)[0].lower() for header in forwarded]
    assert names.count("content-length") == 1 and "transfer-encoding" not in names, forwarded
    assert f"Content-Length: {len(inner)}" in forwarded
    assert received == inner.decode()
    assert watch.sent.count(f"{watch.marker}-inner") == 1, watch.sent


@pytest.mark.parametrize("behind", [False, True], ids=["alone", "a-request-behind"])
@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_a_chunked_body_sent_after_the_headers_reaches_the_service_whole(
    running: Bundle, proxy: Proxy, host: str, port: int, behind: bool
) -> None:
    """The headers first, each chunk half a second later: nginx still waits for the last
    chunk and sends the service its own length (`proxy_request_buffering on`,
    forwarded.conf). Without it, nginx would start the request at once and pass the
    client's chunks on as they came. A request behind the last chunk is the client's
    next, and a TRACE is refused by nginx."""
    with watching(running, proxy, host, port) as watch:
        inner = _inner(host, f"{watch.marker}-inner")
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        head = _request(host, target, ["Transfer-Encoding: chunked"], b"")
        last = _chunk(inner[5:])
        if behind:
            head = head.replace(b"Connection: close\r\n", b"")
            second = f"TRACE /?m={watch.marker}-second HTTP/1.1\r\nHost: {host}\r\n"
            last += second.encode() + b"Connection: close\r\n\r\n"
        first = b"5\r\n" + inner[:5] + b"\r\n"
        answers, closed = exchange(proxy, host, port, head, first, last)

    assert [a.from_proxy for a in answers] == ([False, True] if behind else [False]), answers
    assert [a.status for a in answers][1:] == ([405] if behind else [])
    assert closed
    _assert_framed_by_nginx(watch, inner)
    assert f"{watch.marker}-second" not in watch.sent, watch.sent


@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_what_follows_a_body_is_a_request_of_the_clients_own(
    running: Bundle, proxy: Proxy, host: str, port: int
) -> None:
    """Bytes past `Content-Length` are the next request on the connection, which nginx
    reads and judges as any other: here a TRACE, which it refuses by itself. The service
    gets the declared body alone."""
    with watching(running, proxy, host, port) as watch:
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        second = f"TRACE /?m={watch.marker}-second HTTP/1.1\r\nHost: {host}\r\n"
        request = _request(host, target, ["Content-Length: 3"], b"abc")
        request = request.replace(b"Connection: close\r\n", b"") + second.encode()
        request += b"Connection: close\r\n\r\n"
        answers, closed = exchange(proxy, host, port, request)

    assert [a.from_proxy for a in answers] == [False, True], answers
    assert answers[1].status == 405
    assert closed
    _, forwarded, received = watch.request(f"{watch.marker}-outer")
    assert "Content-Length: 3" in forwarded and received == "abc", forwarded
    assert f"{watch.marker}-second" not in watch.sent, watch.sent


def _http_2_post(
    proxy: Proxy, host: str, port: int, target: str, declared: int, body: bytes, output: Path
) -> str:
    """POST `body` over HTTP/2 with curl, declaring `declared` bytes; the HTTP version and
    status, the answer's body in `output`. curl sends the length as given."""
    curl = shutil.which("curl")
    assert curl is not None, "curl is needed to speak HTTP/2 (ASVS 4.2.1 is not checked without)"
    published = proxy.ports[port]
    command = [curl, "--silent", "--http2", "--max-time", "30", "--cacert", str(proxy.certificate)]
    command += ["--resolve", f"{host}:{published}:127.0.0.1", "--output", str(output)]
    command += ["--write-out", "%{http_version} %{http_code}"]
    command += ["--header", f"Content-Length: {declared}", "--data-binary", "@-"]
    result = subprocess.run(
        [*command, f"https://{host}:{published}{target}"],
        input=body,
        capture_output=True,
        timeout=60,
        check=True,
    )
    return result.stdout.decode()


@pytest.mark.parametrize(("declared", "sent"), [(10, 3), (2, 6)])
@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_an_http_2_body_of_another_length_than_declared_is_refused(
    running: Bundle, proxy: Proxy, tmp_path: Path, host: str, port: int, declared: int, sent: int
) -> None:
    """ASVS 4.2.1 over HTTP/2: DATA frames that do not add up to `content-length`."""
    with watching(running, proxy, host, port) as watch:
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        got = _http_2_post(proxy, host, port, target, declared, b"x" * sent, tmp_path / "body")

    assert got == "2 400"
    assert NGINX_PAGE in (tmp_path / "body").read_bytes()
    assert f"{watch.marker}-outer" not in watch.sent, watch.sent


@pytest.mark.parametrize(("host", "port"), _LISTENERS)
def test_an_http_2_body_reaches_the_service_as_http_1_1_with_its_length(
    running: Bundle, proxy: Proxy, tmp_path: Path, host: str, port: int
) -> None:
    """The control of the test above: the length as declared goes on."""
    with watching(running, proxy, host, port) as watch:
        target = f"{_POSTED[host]}?m={watch.marker}-outer"
        got = _http_2_post(proxy, host, port, target, 3, b"abc", tmp_path / "body")

    assert got.startswith("2 "), got
    assert NGINX_PAGE not in (tmp_path / "body").read_bytes()
    line, forwarded, received = watch.request(f"{watch.marker}-outer")
    assert line.endswith(" HTTP/1.1") and "Content-Length: 3" in forwarded and received == "abc"


# --- The consoles in a browser -------------------------------------------------------------

_BROWSER_TIMEOUT_MS: Final = 30_000
# What Chromium writes when a content policy refuses something.
_CSP_REFUSAL: Final = re.compile("content security policy", re.IGNORECASE)


@pytest.fixture(scope="module")
def browsers(running: Bundle) -> Iterator[str]:
    with browsers_on(running) as endpoint:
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
            refused: list[str] = []
            page.on("console", lambda message: refused.append(message.text))
            yield page, seen
            # No frame, script or style was refused by a content policy.
            assert [text for text in refused if _CSP_REFUSAL.search(text)] == []
        finally:
            await browser.close()


def _refused(seen: list[Response]) -> list[str]:
    return [f"{r.status} {r.request.method} {r.url}" for r in seen if r.status >= 400]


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
        await page.goto(ADMIN_CONSOLE)
        await page_sign_in(page, admin)
        await page.fill("#otp", totp(secret))
        await page.click("#kc-login")
        await expect(page.get_by_test_id("nav-item-users")).to_be_visible()

        # Unlock.
        await page_open_user(page, locked)
        switch = page.get_by_test_id("user-locked-switch")
        await expect(switch).to_be_checked()
        async with page.expect_response(lambda r: r.request.method == "PUT") as saved:
            await switch.click(force=True)
        assert (await saved.value).status == 204
        assert operator.get(lock)["disabled"] is False

        # Approve.
        await page_open_user(page, pending)
        await page_approve(page, pending_id)
        roles = operator.get(f"openit/users/{pending_id}/role-mappings/realm")
        assert "patient" in {role["name"] for role in roles}

        # A temporary password.
        await page_open(page, "credentials", f"/users/{pending_id}/credentials")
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
            await page_open(page, tab, f"/users/{pending_id}{path}")
        await page_open(page, "nav-item-groups", "/admin/realms/openit/groups")
        await page_open(page, "nav-item-roles", "/admin/realms/openit/roles")
        await page_open(page, "nav-item-user-federation", "/admin/realms/openit/components")
        await page_open(page, "nav-item-realm-settings", "/admin/realms/openit/")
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
        await page_sign_in(page, username)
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
        await page_sign_in(page, username)
        await page_open(page, "nav-item-realms", "/admin/realms")
        await page.locator("a", has_text="openit").first.click()
        await page_open(page, "nav-item-users", "/admin/realms/openit/ui-ext/brute-force-user")
        await page.wait_for_load_state("networkidle")

    assert _refused(seen) == []
    assert [r.url for r in seen if not r.url.startswith(f"{MASTER}/")] == []


def test_the_answer_for_a_service_that_is_away_carries_them(running: Bundle, proxy: Proxy) -> None:
    running.compose("stop", "app")
    try:
        # 502 once Docker's DNS has dropped the name, else 504 after the connect timeout.
        answer = proxy.raw("GET", DOMAIN, "/", timeout=90)
    finally:
        running.compose("up", "--detach", "--wait", "app")

    assert answer.status in (502, 504) and answer.from_proxy, answer.body
    _assert_security_headers(answer)


# --- Limits by address -------------------------------------------------------------------

_LOGIN: Final = "/realms/openit/login-actions/authenticate"
_REGISTRATIONS: Final = "/realms/openit/protocol/openid-connect/registrations"
_OIDC: Final = "/realms/openit/protocol/openid-connect"
_TOKEN: Final = f"{_OIDC}/token"
# The other endpoints that take a client's credentials, counted with the token's.
_CLIENT_ENDPOINTS: Final = tuple(
    f"{_OIDC}/{name}" for name in ("revoke", "ext/ciba/auth", "ext/par/request", "auth/device")
)


def _statuses(proxy: Proxy, path: str, times: int, *, port: int = 443) -> list[int]:
    return [proxy.raw("POST", AUTH_DOMAIN, path, port=port, body=b"").status for _ in range(times)]


def test_off_limits_nothing(proxy: Proxy) -> None:
    for path in (_LOGIN, _REGISTRATIONS, _TOKEN, *_CLIENT_ENDPOINTS):
        assert 429 not in _statuses(proxy, path, 20), path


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
    assert _statuses(limited, f"{_REGISTRATIONS}/", 1) == [429]

    # The token endpoint has a count of its own.
    tokens = _statuses(limited, _TOKEN, 8)
    assert 429 not in tokens[:4] and tokens[4:] == [429] * 4, tokens
    for path in (f"{_TOKEN}/introspect", f"{_TOKEN}/", *_CLIENT_ENDPOINTS):
        assert _statuses(limited, path, 1) == [429], path
        assert _statuses(limited, f"{path.rstrip('/')}/", 1) == [429], path
    refused = limited.raw("POST", AUTH_DOMAIN, _TOKEN, body=b"")
    assert refused.status == 429
    _assert_security_headers(refused)
    # The browser's authorization endpoint is not one of them.
    assert _statuses(limited, f"{_OIDC}/auth", 1) != [429]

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
