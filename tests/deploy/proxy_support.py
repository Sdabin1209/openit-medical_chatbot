"""Reaching the bundle's proxy from the test host, and its Keycloak through it.

The test override publishes the proxy's ports 80, 443 and 8443 on free loopback ports.
`Proxy` sends a request for the real names (`https://openit.test/...`) to them, with the
name in the TLS handshake and the `Host` header, so cookies and redirects work as on the
real ports. `Proxy.raw` sends a path exactly as written, which httpx would tidy.

`Operator` is the Admin API through the second listener (8443), as the master realm's
service account. The logins drive Keycloak's own forms.

`browsers_on` starts browsers that reach the proxy by its real names and ports; the
`page_*` helpers drive the login and registration forms and the admin console in them.
"""

import http.client
import socket
import ssl
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx
from playwright.async_api import Page, expect

from tests.deploy.compose_support import AUTH_DOMAIN, DOMAIN, Bundle
from tests.support.browser import browser_server_on
from tests.support.keycloak import (
    ADMIN_GROUP,
    CONFIG_CLIENT_ID,
    PATIENT_ROLE,
    REALM,
    callback_code,
    page_forms,
    pkce_pair,
    totp,
    user_credentials,
)

APP = f"https://{DOMAIN}"
AUTH = f"https://{AUTH_DOMAIN}"
MASTER = f"https://{AUTH_DOMAIN}:8443"
REALM_URL = f"{AUTH}/realms/{REALM}"
ACCOUNT_CONSOLE = f"{REALM_URL}/account/"
ADMIN_CONSOLE = f"{AUTH}/admin/{REALM}/console/"
PASSWORD: Final = "correct horse battery staple"
# The body of every answer nginx makes itself (`server_tokens off`).
NGINX_PAGE: Final = b"<center>nginx</center>"
_TIMEOUT = 30.0


@dataclass(frozen=True)
class Answer:
    """A response to `Proxy.raw`; `headers` keeps every header line."""

    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes

    def all(self, name: str) -> list[str]:
        return [value for found, value in self.headers if found.lower() == name.lower()]

    @property
    def from_proxy(self) -> bool:
        """nginx answered by itself; no service saw the request."""
        return NGINX_PAGE in self.body


class _ToLoopback(httpx.HTTPTransport):
    """Send each request to the published port of the port it names on `host` (loopback),
    keeping the name for TLS and `Host`. The client still sees the request it made."""

    def __init__(
        self, ports: Mapping[int, int], context: ssl.SSLContext, host: str = "127.0.0.1"
    ) -> None:
        super().__init__(verify=context, http2=False)
        self._ports = ports
        self._host = host

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        port = request.url.port or (443 if request.url.scheme == "https" else 80)
        sent = httpx.Request(
            request.method,
            request.url.copy_with(host=self._host, port=self._ports[port]),
            headers=request.headers,
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": request.url.host},
        )
        return super().handle_request(sent)


class Proxy:
    """The running proxy of one install. Make it again after the container is."""

    def __init__(self, install: Bundle) -> None:
        self.ports = {port: install.published("proxy", port) for port in (80, 443, 8443)}
        self.certificate = install.directory / "tls.crt"

    def context(self) -> ssl.SSLContext:
        """Verifies the install's self-signed certificate."""
        return ssl.create_default_context(cafile=str(self.certificate))

    def client(self) -> httpx.Client:
        """A user agent with its own cookies; redirects are not followed."""
        return httpx.Client(
            transport=_ToLoopback(self.ports, self.context()),
            follow_redirects=False,
            timeout=_TIMEOUT,
        )

    def raw(
        self,
        method: str,
        host: str,
        path: str,
        *,
        port: int = 443,
        headers: Sequence[tuple[str, str]] = (),
        body: bytes | None = None,
        timeout: float = _TIMEOUT,
    ) -> Answer:
        """One request whose path goes out byte for byte; port 80 is plain HTTP."""
        connection = http.client.HTTPConnection("127.0.0.1", self.ports[port], timeout=timeout)
        plain = socket.create_connection(("127.0.0.1", self.ports[port]), timeout=timeout)
        connection.sock = (
            plain if port == 80 else self.context().wrap_socket(plain, server_hostname=host)
        )
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            connection.putheader("Host", host)
            for name, value in headers:
                connection.putheader(name, value)
            if body is not None:
                connection.putheader("Content-Length", str(len(body)))
            connection.endheaders(body)
            response = connection.getresponse()
            return Answer(response.status, tuple(response.getheaders()), response.read())
        finally:
            connection.close()


@dataclass(frozen=True)
class Operator:
    """The openit realm's users through 8443, as the master realm's service account."""

    client: httpx.Client
    secret: str

    def token(self) -> str:
        response = self.client.post(
            f"{MASTER}/realms/master/protocol/openid-connect/token",
            data={"grant_type": "client_credentials"},
            auth=(CONFIG_CLIENT_ID, self.secret),
        )
        response.raise_for_status()
        token: str = response.json()["access_token"]
        return token

    def request(self, method: str, path: str, *, json: Any = None) -> httpx.Response:
        """`path` under `/admin/realms/`; raises when Keycloak refuses."""
        response = self.client.request(
            method,
            f"{MASTER}/admin/realms/{path}",
            json=json,
            headers={"Authorization": f"Bearer {self.token()}"},
        )
        response.raise_for_status()
        return response

    def get(self, path: str) -> Any:
        return self.request("GET", path).json()

    def make_user(
        self,
        username: str,
        *,
        realm: str = REALM,
        roles: Sequence[str] = (),
        admin: bool = False,
        otp_secret: str | None = None,
        password: str = PASSWORD,
    ) -> str:
        """An enabled user with `password`; its id. `admin` puts it in openit-admins."""
        created = self.request(
            "POST",
            f"{realm}/users",
            json={
                "username": username,
                "enabled": True,
                "credentials": user_credentials(password, otp_secret),
            },
        )
        user_id = created.headers["location"].rsplit("/", 1)[1]
        if roles:
            found = [self.get(f"{realm}/roles/{name}") for name in roles]
            self.request("POST", f"{realm}/users/{user_id}/role-mappings/realm", json=found)
        if admin:
            group = self.get(f"{realm}/group-by-path/{ADMIN_GROUP}")
            self.request("PUT", f"{realm}/users/{user_id}/groups/{group['id']}")
        return user_id

    def patient(
        self, username: str, *, otp_secret: str | None = None, password: str = PASSWORD
    ) -> str:
        return self.make_user(
            username, roles=(PATIENT_ROLE,), otp_secret=otp_secret, password=password
        )

    def credential_types(self, user_id: str) -> list[str]:
        return sorted(c["type"] for c in self.get(f"{REALM}/users/{user_id}/credentials"))


def submit(
    client: httpx.Client, page: httpx.Response, form_id: str, fields: Mapping[str, str]
) -> httpx.Response:
    """POST `fields` to the action of the form `form_id` on `page`."""
    actions = page_forms(page.text).actions
    assert form_id in actions, f"no form {form_id!r} on the page; forms: {sorted(actions)}"
    return client.post(actions[form_id], data=dict(fields))


def follow(client: httpx.Client, response: httpx.Response, stop_at: str) -> httpx.Response:
    """Follow redirects up to the one that leads to `stop_at`."""
    while response.is_redirect and not response.headers["location"].startswith(stop_at):
        response = client.get(response.headers["location"])
    return response


def web_login(client: httpx.Client, username: str, password: str = PASSWORD) -> None:
    """The app's web login, through Keycloak's form, leaving the session cookie."""
    start = client.get(f"{APP}/auth/login")
    assert start.status_code == 302, start.text
    page = client.get(start.headers["location"])
    assert page.status_code == 200, page.text
    sent = submit(client, page, "kc-form-login", {"username": username, "password": password})
    landed = follow(client, sent, f"{APP}/auth/callback")
    assert landed.is_redirect, landed.text
    done = client.get(landed.headers["location"])
    assert done.status_code == 303, done.text


def account_token(client: httpx.Client, username: str, otp_secret: str) -> str:
    """An access token of the account console, after password and code."""
    verifier, challenge = pkce_pair()
    params = {
        "client_id": "account-console",
        "redirect_uri": ACCOUNT_CONSOLE,
        "response_type": "code",
        "scope": "openid",
        "state": "state",
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    page = client.get(f"{REALM_URL}/protocol/openid-connect/auth?{urlencode(params)}")
    assert page.status_code == 200, page.text
    sent = submit(client, page, "kc-form-login", {"username": username, "password": PASSWORD})
    asked = follow(client, sent, ACCOUNT_CONSOLE)
    sent = submit(client, asked, "kc-otp-login-form", {"otp": totp(otp_secret)})
    landed = follow(client, sent, ACCOUNT_CONSOLE)
    code = callback_code(landed, ACCOUNT_CONSOLE)
    assert code is not None, landed.text
    exchanged = client.post(
        f"{REALM_URL}/protocol/openid-connect/token",
        data={
            "grant_type": "authorization_code",
            "client_id": "account-console",
            "code": code,
            "redirect_uri": ACCOUNT_CONSOLE,
            "code_verifier": verifier,
        },
    )
    assert exchanged.status_code == 200, exchanged.text
    assert parse_qs(urlsplit(landed.headers["location"]).query)["state"] == ["state"]
    token: str = exchanged.json()["access_token"]
    return token


@contextmanager
def browsers_on(running: Bundle) -> Iterator[str]:
    """A browser server on the proxy's public network, where both names are the proxy's
    address and 443 and 8443 are its own ports; its websocket endpoint."""
    network = f"{running.project}_public"
    address = running.containers()["proxy"]["NetworkSettings"]["Networks"][network]["IPAddress"]
    with browser_server_on(network, {DOMAIN: address, AUTH_DOMAIN: address}) as endpoint:
        yield endpoint


async def page_sign_in(page: Page, username: str, password: str = PASSWORD) -> None:
    await page.fill("#username", username)
    await page.fill("#password", password)
    await page.click("#kc-login")


async def page_register(page: Page, username: str, password: str = PASSWORD) -> None:
    """Fill and send the registration form, which the login page links to."""
    await expect(page.locator("#password-confirm")).to_be_visible()
    for selector, text in (
        ("#username", username),
        ("#password", password),
        ("#password-confirm", password),
        ("#email", f"{username}@example.test"),
        ("#firstName", "길동"),
        ("#lastName", "홍"),
    ):
        box = page.locator(selector)
        if await box.count():  # Which the realm's user profile shows.
            await box.fill(text)
    await page.locator('#kc-register-form [type="submit"]').click()


async def page_open(page: Page, test_id: str, path: str) -> None:
    """Click in the admin console, and wait for it to read `path`."""
    async with page.expect_response(lambda r: path in r.url):
        await page.get_by_test_id(test_id).click()


async def page_open_user(page: Page, username: str) -> None:
    await page_open(page, "nav-item-users", "/ui-ext/brute-force-user")
    await page.locator("tbody a", has_text=username).click()
    await expect(page.get_by_test_id("view-header")).to_contain_text(username)
    await page.wait_for_load_state("networkidle")


async def page_approve(page: Page, user_id: str) -> None:
    """On the page of the user `user_id` in the admin console: give the patient role."""
    await page_open(page, "role-mapping-tab", f"/users/{user_id}/role-mappings")
    await page.get_by_test_id("add-role-mapping-button").click()
    await page_open(page, "roles-role", "/role-mappings/realm/available")
    row = page.get_by_role("dialog").locator("tbody tr", has_text=PATIENT_ROLE)
    await row.get_by_role("checkbox").check()
    async with page.expect_response(lambda r: r.request.method == "POST") as assigned:
        await page.get_by_test_id("assign").click()
    assert (await assigned.value).status == 204
