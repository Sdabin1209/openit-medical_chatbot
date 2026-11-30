"""A throwaway Keycloak with the deploy realm applied: one container per session
(`keycloak`), or one of the caller's own (`running_keycloak`).

The realm is applied the way the install applies it: keycloak-config-cli, with
deploy/keycloak/config-cli.settings, over deploy/keycloak/openit-realm.json, then
deploy/keycloak/set-master-url.sh, with their install-time values set to test values. The
common-password list is mounted where `passwordBlacklist` reads it, and the login theme
where Keycloak finds themes, as compose.yaml mounts both. Tests get user tokens
through a test-only client that this fixture adds over the Admin API with direct access
grants on; the realm file never has such a client.

`bundle_keycloak` is the same apply against Keycloak as the bundle runs it (`start`, no
human admin), for the tests of the apply itself.

Keycloak marks its login cookies Secure, and httpx sends no Secure cookie over plain
http (docs/research/keycloak-and-auth.md §4.2), so `FormBrowser` carries them by hand.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from types import TracebackType
from typing import Any, Self
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from dotenv import dotenv_values
from keycloak import KeycloakAdmin, KeycloakOpenIDConnection
from testcontainers.community.keycloak import KeycloakContainer
from testcontainers.core.container import DockerContainer
from testcontainers.core.network import Network

from tests.support.docker_probe import docker_unreachable

IMAGE_ENV = "OPENIT_TEST_KEYCLOAK_IMAGE"
DEFAULT_IMAGE = "quay.io/keycloak/keycloak:26.8.2"
CONFIG_IMAGE_ENV = "OPENIT_TEST_KEYCLOAK_CONFIG_IMAGE"
DEFAULT_CONFIG_IMAGE = (
    "adorsys/keycloak-config-cli:6.6.0-26.8.1"
    "@sha256:1fafe0823820981c5d33d0e7682a27a817f4a178ab6933387a5c2fca366f92f2"
)

DEPLOY_DIR = Path(__file__).resolve().parents[2] / "deploy" / "keycloak"
REALM_FILE = DEPLOY_DIR / "openit-realm.json"
CONFIG_SETTINGS = DEPLOY_DIR / "config-cli.settings"
MASTER_URL_SCRIPT = DEPLOY_DIR / "set-master-url.sh"
MASTER_URL_SCRIPT_IN_CONTAINER = "/opt/openit/" + MASTER_URL_SCRIPT.name
PASSWORD_LIST = DEPLOY_DIR / "openit-common-passwords.txt"
# passwordBlacklist(<name>) reads <data dir>/password-blacklists/<name>.
PASSWORD_LIST_IN_CONTAINER = "/opt/keycloak/data/password-blacklists/" + PASSWORD_LIST.name
# The realm's login theme (`loginTheme`), mounted as compose.yaml mounts it.
THEME = DEPLOY_DIR / "themes" / "openit"
THEME_IN_CONTAINER = "/opt/keycloak/themes/" + THEME.name

REALM = "openit"
WEB_CLIENT_ID = "openit-web"
BACKEND_CLIENT_ID = "openit-backend"
AUDIENCE_SCOPE = "openit-backend-audience"
ADMIN_GROUP = "openit-admins"
PATIENT_ROLE = "patient"
TEST_CLIENT_ID = "openit-test-direct"
# The policy the realms' screens are sent (ASVS 3.4.3, 3.4.6), and what Keycloak makes of
# it for the pages its consoles load in a frame: no `frame-ancestors`. On those pages the
# proxy adds a second policy, FRAMED_ANCESTORS, and a browser enforces both.
# tests/deploy/test_content_policy.py says what they do and do not block.
SCREEN_POLICY = (
    "frame-src 'self'; frame-ancestors 'self'; object-src 'none'; base-uri 'none';"
    " script-src 'self' 'unsafe-inline';"
)
FRAMED_POLICY = SCREEN_POLICY.replace(" frame-ancestors 'self';", "")
FRAMED_ANCESTORS = "frame-ancestors 'self'"
# Those pages, under /realms/<realm>/protocol/openid-connect/.
FRAMED_PAGES = ("login-status-iframe.html", "3p-cookies/step1.html", "3p-cookies/step2.html")
# The master realm's service account, which config-cli logs in as.
CONFIG_CLIENT_ID = "openit-config"
# The name config-cli's settings reach Keycloak by.
KEYCLOAK_HOST = "keycloak"

# Test value of the install-time OPENIT_PUBLIC_BASE_URL. Nothing serves it: a login
# ends at a redirect to it, and the test reads the code from that redirect.
PUBLIC_BASE_URL = "https://openit.test"
REDIRECT_URI = PUBLIC_BASE_URL + "/auth/callback"
# Test value of the install-time OPENIT_AUTH_DOMAIN, the login server's public name.
AUTH_DOMAIN = "auth.openit.test"

# The install values the bundle gives keycloak-config.
_CONFIG_CLI_VALUES = (
    "KEYCLOAK_CLIENTSECRET",
    "OPENIT_PUBLIC_BASE_URL",
    "OPENIT_WEB_CLIENT_SECRET",
    "OPENIT_BACKEND_CLIENT_SECRET",
)

_TIMEOUT = 10.0
_START_TIMEOUT_S = 180.0
_APPLY_TIMEOUT_S = 300


def user_credentials(password: str, otp_secret: str | None = None) -> list[dict[str, Any]]:
    """The `credentials` of a new user's representation: the password and, with
    `otp_secret` (base32), a TOTP credential as if the user had set one up."""
    credentials: list[dict[str, Any]] = [
        {"type": "password", "value": password, "temporary": False}
    ]
    if otp_secret is not None:
        credentials.append(
            {
                "type": "otp",
                "secretData": json.dumps({"value": otp_secret}),
                "credentialData": json.dumps(
                    {
                        "subType": "totp",
                        "digits": 6,
                        "period": 30,
                        "algorithm": "HmacSHA1",
                        "secretEncoding": "BASE32",
                    }
                ),
            }
        )
    return credentials


@dataclass(frozen=True)
class KeycloakRealm:
    """The running openit realm and the helpers tests use on it."""

    url: str
    admin: KeycloakAdmin
    web_client_secret: str
    backend_client_secret: str
    realm: str = REALM

    @property
    def realm_url(self) -> str:
        return f"{self.url}/realms/{self.realm}"

    @property
    def admin_url(self) -> str:
        return f"{self.url}/admin/realms/{self.realm}"

    @property
    def auth_endpoint(self) -> str:
        return f"{self.realm_url}/protocol/openid-connect/auth"

    @property
    def token_endpoint(self) -> str:
        return f"{self.realm_url}/protocol/openid-connect/token"

    @property
    def introspection_endpoint(self) -> str:
        return f"{self.token_endpoint}/introspect"

    def make_user(
        self,
        username: str,
        password: str,
        roles: Sequence[str] = (),
        groups: Sequence[str] = (),
        *,
        otp_secret: str | None = None,
    ) -> str:
        """Create an enabled user and return its id, which is the `sub` of its tokens.

        `roles` are realm roles, `groups` group names. With `otp_secret` (base32) the
        user also has a TOTP credential, as if they had set one up.
        """
        credentials = user_credentials(password, otp_secret)
        sub = self.admin.create_user(
            {"username": username, "enabled": True, "credentials": credentials}
        )
        if roles:
            self.admin.assign_realm_roles(sub, [self.admin.get_realm_role(r) for r in roles])
        for group in groups:
            self.admin.group_user_add(sub, self.admin.get_group_by_path("/" + group)["id"])
        return sub

    def user_token(self, username: str, password: str) -> dict[str, Any]:
        """A token response for the user by password grant through the test-only client.
        Raises httpx.HTTPStatusError when Keycloak refuses."""
        response = httpx.post(
            self.token_endpoint,
            data={
                "grant_type": "password",
                "client_id": TEST_CLIENT_ID,
                "username": username,
                "password": password,
                "scope": "openid",
            },
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body

    def client_token(self, client_id: str, client_secret: str) -> dict[str, Any]:
        """A client-credentials token response. Raises httpx.HTTPStatusError on refusal."""
        response = httpx.post(
            self.token_endpoint,
            data={"grant_type": "client_credentials"},
            auth=(client_id, client_secret),
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body

    def introspect(self, token: str) -> dict[str, Any]:
        """Introspect as openit-backend, the way the app checks every request."""
        response = httpx.post(
            self.introspection_endpoint,
            data={"token": token},
            auth=(BACKEND_CLIENT_ID, self.backend_client_secret),
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body


def _on_loopback(container: DockerContainer) -> None:
    """Publish the container's exposed ports on the loopback only (testcontainers
    publishes on every interface)."""
    for port in list(container.ports):
        container.ports[port] = ("127.0.0.1", None)  # type: ignore[assignment]


def _log_tail(container: DockerContainer, lines: int) -> str:
    try:
        stdout, stderr = container.get_logs()
    except Exception:
        return "(no log)"
    return b"\n".join((stdout + stderr).splitlines()[-lines:]).decode(errors="replace")


def install_values(
    public_base_url: str, web_secret: str, backend_secret: str, config_secret: str
) -> dict[str, str]:
    """What the one-shot services get beside config-cli.settings."""
    return {
        "KEYCLOAK_CLIENTSECRET": config_secret,
        "OPENIT_PUBLIC_BASE_URL": public_base_url,
        "OPENIT_WEB_CLIENT_SECRET": web_secret,
        "OPENIT_BACKEND_CLIENT_SECRET": backend_secret,
        "OPENIT_AUTH_DOMAIN": AUTH_DOMAIN,
    }


def config_cli_environment(values: Mapping[str, str]) -> dict[str, str]:
    """keycloak-config-cli's environment, exactly as the bundle's: the settings file and
    the install values it is given (one that `values` lacks is left out)."""
    environment: dict[str, str] = {}
    for name, value in dotenv_values(CONFIG_SETTINGS, interpolate=False).items():
        assert value is not None, name
        environment[name] = value
    return environment | {name: values[name] for name in _CONFIG_CLI_VALUES if name in values}


def master_url_environment(values: Mapping[str, str]) -> dict[str, str]:
    """set-master-url.sh's environment."""
    sources = (
        ("OPENIT_AUTH_DOMAIN", "OPENIT_AUTH_DOMAIN"),
        ("KC_CLI_CLIENT_SECRET", "KEYCLOAK_CLIENTSECRET"),
    )
    return {name: values[source] for name, source in sources if source in values}


class ApplyError(RuntimeError):
    """A one-shot step of the apply ended with an error; the message ends with its log."""


def _run_once(container: DockerContainer, step: str) -> None:
    """Run a one-shot container to its end and remove it."""
    try:
        container.start()
        ended = container.get_wrapped_container().wait(timeout=_APPLY_TIMEOUT_S)
        if ended["StatusCode"] != 0:
            raise ApplyError(f"{step} failed:\n{_log_tail(container, 60)}")
    finally:
        container.stop()


def apply_realm_file(
    network: Network, values: Mapping[str, str], realm_file: Path = REALM_FILE
) -> None:
    """Run keycloak-config-cli once against the Keycloak named `keycloak` on `network`,
    as the bundle's one-shot service does."""
    container = DockerContainer(os.environ.get(CONFIG_IMAGE_ENV, DEFAULT_CONFIG_IMAGE))
    container.with_network(network)
    for name, value in config_cli_environment(values).items():
        container.with_env(name, value)
    container.with_volume_mapping(realm_file, f"/config/{REALM_FILE.name}", "ro")
    _run_once(container, "keycloak-config-cli")


def set_master_url(network: Network, values: Mapping[str, str]) -> None:
    """Run set-master-url.sh once in the Keycloak image, as the bundle does after
    config-cli."""
    container = DockerContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE))
    container.with_network(network)
    container.with_kwargs(entrypoint=["/bin/sh", MASTER_URL_SCRIPT_IN_CONTAINER])
    container.with_volume_mapping(MASTER_URL_SCRIPT, MASTER_URL_SCRIPT_IN_CONTAINER, "ro")
    for name, value in master_url_environment(values).items():
        container.with_env(name, value)
    _run_once(container, "set-master-url")


def apply_realm(network: Network, values: Mapping[str, str], realm_file: Path = REALM_FILE) -> None:
    """Everything an install or update applies to Keycloak, in its order."""
    apply_realm_file(network, values, realm_file)
    set_master_url(network, values)


def _keycloak_container(
    container: DockerContainer, network: Network, config_secret: str, env: Mapping[str, str]
) -> None:
    """What every test Keycloak has, as the bundle's does: the password list, the
    config-cli service account and its name on the network."""
    container.with_volume_mapping(PASSWORD_LIST, PASSWORD_LIST_IN_CONTAINER, "ro")
    container.with_volume_mapping(THEME, THEME_IN_CONTAINER, "ro")
    container.with_network(network)
    container.with_network_aliases(KEYCLOAK_HOST)
    container.with_env("KC_BOOTSTRAP_ADMIN_CLIENT_ID", CONFIG_CLIENT_ID)
    container.with_env("KC_BOOTSTRAP_ADMIN_CLIENT_SECRET", config_secret)
    for name, value in env.items():
        container.with_env(name, value)


def _start(container: DockerContainer) -> None:
    """Start the container. A server that stops says why only in its log, so a failed
    start carries the end of that log."""
    try:
        container.start()
    except Exception as error:
        raise RuntimeError(f"Keycloak did not start:\n{_log_tail(container, 15)}") from error


def _add_test_client(admin: KeycloakAdmin) -> None:
    """The test-only client: public, password grant on, and the backend audience the way
    openit-web has it, so its user tokens pass the app's introspection."""
    client_uuid = admin.create_client(
        {
            "clientId": TEST_CLIENT_ID,
            "name": "test only: password grant",
            "enabled": True,
            "publicClient": True,
            "standardFlowEnabled": False,
            "implicitFlowEnabled": False,
            "directAccessGrantsEnabled": True,
            "serviceAccountsEnabled": False,
        }
    )
    scope = next(s for s in admin.get_client_scopes() if s["name"] == AUDIENCE_SCOPE)
    admin.add_client_default_client_scope(client_uuid, scope["id"], {})


@contextmanager
def running_keycloak(
    public_base_url: str = PUBLIC_BASE_URL, env: Mapping[str, str] | None = None
) -> Iterator[KeycloakRealm]:
    """A Keycloak with the deploy realm, removed on exit. `public_base_url` is the app's
    address, where the realm sends the browser after a login; `env` adds container
    settings (`KC_*`).

    It runs `start-dev` over plain http, with a human admin in the master realm beside
    config-cli's service account for the tests' own Admin API calls."""
    web_secret = secrets.token_urlsafe(32)
    backend_secret = secrets.token_urlsafe(32)
    config_secret = secrets.token_urlsafe(32)
    with Network() as network:
        container = KeycloakContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE))
        _on_loopback(container)
        _keycloak_container(container, network, config_secret, env or {})
        try:
            _start(container)
            apply_realm(
                network,
                install_values(public_base_url, web_secret, backend_secret, config_secret),
            )
            admin = container.get_client(realm_name=REALM, user_realm_name="master")
            _add_test_client(admin)
            yield KeycloakRealm(
                url=container.get_url(),
                admin=admin,
                web_client_secret=web_secret,
                backend_client_secret=backend_secret,
            )
        finally:
            container.stop()


@dataclass(frozen=True)
class BundleKeycloak:
    """Keycloak as the bundle runs it, reached by the tests on a loopback port and by
    config-cli on its network."""

    container: DockerContainer
    network: Network
    values: Mapping[str, str]

    @property
    def url(self) -> str:
        # The port is read each time: a restart publishes a new one.
        return f"http://127.0.0.1:{self.container.get_exposed_port(8080)}"

    def wait_ready(self) -> None:
        deadline = time.monotonic() + _START_TIMEOUT_S
        while True:
            try:
                port = self.container.get_exposed_port(9000)
                ready = httpx.get(f"http://127.0.0.1:{port}/health/ready", timeout=2.0)
                if ready.status_code == 200:
                    return
            except (httpx.HTTPError, ConnectionError, KeyError):
                pass
            state = self.container.get_wrapped_container()
            state.reload()
            if state.status == "exited" or time.monotonic() > deadline:
                raise RuntimeError(f"Keycloak is not ready:\n{_log_tail(self.container, 30)}")
            time.sleep(1.0)

    def restart(self) -> None:
        self.container.get_wrapped_container().restart(timeout=60)
        self.wait_ready()

    def apply(self, realm_file: Path = REALM_FILE) -> None:
        apply_realm(self.network, self.values, realm_file)

    def token(
        self, realm: str, data: Mapping[str, str], auth: tuple[str, str] | None = None
    ) -> dict[str, Any]:
        """A token response from `realm`. Raises httpx.HTTPStatusError on refusal."""
        response = httpx.post(
            f"{self.url}/realms/{realm}/protocol/openid-connect/token",
            data=dict(data),
            auth=auth,
            timeout=_TIMEOUT,
        )
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body

    def service_token(self) -> str:
        """A token of the master realm's service account."""
        body = self.token(
            "master",
            {"grant_type": "client_credentials"},
            auth=(CONFIG_CLIENT_ID, self.values["KEYCLOAK_CLIENTSECRET"]),
        )
        access: str = body["access_token"]
        return access

    def admin(self, realm: str = REALM) -> KeycloakAdmin:
        """The Admin API on `realm`, as the master realm's service account."""
        connection = KeycloakOpenIDConnection(
            server_url=self.url,
            realm_name=realm,
            user_realm_name="master",
            client_id=CONFIG_CLIENT_ID,
            client_secret_key=self.values["KEYCLOAK_CLIENTSECRET"],
        )
        return KeycloakAdmin(connection=connection)


@contextmanager
def bundle_keycloak() -> Iterator[BundleKeycloak]:
    """An empty Keycloak in production mode behind a proxy, with the install's only
    master-realm login, removed on exit. Nothing is applied to it yet."""
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    values = install_values(PUBLIC_BASE_URL, *(secrets.token_urlsafe(32) for _ in range(3)))
    env = {
        "KC_HOSTNAME": f"https://{AUTH_DOMAIN}",
        "KC_HTTP_ENABLED": "true",
        "KC_PROXY_HEADERS": "xforwarded",
        "KC_HEALTH_ENABLED": "true",
    }
    with Network() as network:
        container = DockerContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE))
        container.with_command("start").with_exposed_ports(8080, 9000)
        _on_loopback(container)
        _keycloak_container(container, network, values["KEYCLOAK_CLIENTSECRET"], env)
        try:
            _start(container)
            keycloak = BundleKeycloak(container, network, values)
            keycloak.wait_ready()
            yield keycloak
        finally:
            container.stop()


@pytest.fixture(scope="session")
def keycloak() -> Iterator[KeycloakRealm]:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    with running_keycloak() as realm:
        yield realm


@pytest.fixture(scope="session")
def keycloak_url(keycloak: KeycloakRealm) -> str:
    return keycloak.url


# Browser-flow helpers.


class _Forms(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.actions: dict[str, str] = {}
        self.inputs: dict[str, list[str]] = {}
        # The hidden inputs' values, which a browser sends back with the form.
        self.hidden: dict[str, dict[str, str]] = {}
        self._current: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "form":
            self._current = values.get("id") or ""
            self.actions[self._current] = values.get("action") or ""
            self.inputs[self._current] = []
            self.hidden[self._current] = {}
        elif tag == "input" and self._current is not None and values.get("name"):
            self.inputs[self._current].append(values["name"] or "")
            if values.get("type") == "hidden":
                self.hidden[self._current][values["name"] or ""] = values.get("value") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._current = None


def page_forms(html: str) -> _Forms:
    forms = _Forms()
    forms.feed(html)
    return forms


class FormBrowser:
    """Drives Keycloak's HTML pages over plain http and keeps their cookies by hand.

    Redirects are not followed past Keycloak: `settle` stops at the first redirect that
    leaves the Keycloak server, which is the redirect to the app's callback.
    """

    def __init__(self, keycloak_url: str) -> None:
        self._keycloak_url = keycloak_url
        self._http = httpx.Client(follow_redirects=False, timeout=_TIMEOUT)
        self._cookies: dict[str, str] = {}

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self._http.close()

    def _keep_cookies(self, response: httpx.Response) -> httpx.Response:
        for header in response.headers.get_list("set-cookie"):
            name, _, value = header.split(";", 1)[0].partition("=")
            if value:
                self._cookies[name.strip()] = value
            else:
                self._cookies.pop(name.strip(), None)
        return response

    def _cookie_header(self) -> dict[str, str]:
        return {"Cookie": "; ".join(f"{k}={v}" for k, v in self._cookies.items())}

    def get(self, url: str, params: Mapping[str, str] | None = None) -> httpx.Response:
        return self._keep_cookies(self._http.get(url, params=params, headers=self._cookie_header()))

    def submit(
        self, page: httpx.Response, form_id: str, fields: Mapping[str, str]
    ) -> httpx.Response:
        """POST `fields` to the action of the form `form_id` on `page`."""
        actions = page_forms(page.text).actions
        if form_id not in actions:
            raise AssertionError(f"no form {form_id!r} on the page; forms: {sorted(actions)}")
        return self._keep_cookies(
            self._http.post(actions[form_id], data=dict(fields), headers=self._cookie_header())
        )

    def settle(self, response: httpx.Response, stop_at: str | None = None) -> httpx.Response:
        """Follow redirects while they stay on the Keycloak server. `stop_at` names a
        redirect URI on Keycloak itself (the account console's) to stop in front of."""
        while response.is_redirect:
            location = response.headers["location"]
            if not location.startswith(self._keycloak_url):
                break
            if stop_at is not None and location.startswith(stop_at):
                break
            response = self.get(location)
        return response


def callback_code(response: httpx.Response, redirect_uri: str = REDIRECT_URI) -> str | None:
    """The authorization code if `response` redirects to `redirect_uri` (by default the
    app's callback) with one."""
    if not response.is_redirect:
        return None
    location = response.headers["location"]
    if not location.startswith(redirect_uri):
        return None
    codes = parse_qs(urlsplit(location).query).get("code")
    return codes[0] if codes else None


def pkce_pair() -> tuple[str, str]:
    """A PKCE code verifier and its S256 challenge (RFC 7636)."""
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def new_otp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii")


def totp(secret: str, at: float | None = None) -> str:
    """The current 6-digit TOTP code (RFC 6238, HMAC-SHA1, 30 s), Keycloak's default."""
    counter = int((time.time() if at is None else at) // 30)
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", counter), "sha1").digest()
    offset = digest[-1] & 0x0F
    code = (int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF) % 1_000_000
    return f"{code:06d}"


def jwt_claims(token: str) -> dict[str, Any]:
    """The claims of a JWT, unverified: tests read what Keycloak put there."""
    payload = token.split(".")[1]
    claims: dict[str, Any] = json.loads(
        base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
    )
    return claims


def audiences(claims: Mapping[str, Any]) -> list[str]:
    aud = claims.get("aud", [])
    return [aud] if isinstance(aud, str) else list(aud)
