"""A throwaway Keycloak with the deploy realm imported: one container per session
(`keycloak`), or one of the caller's own (`running_keycloak`).

The realm is deploy/keycloak/openit-realm.json with its install-time values set to test
values, and the common-password list is mounted where `passwordBlacklist` reads it.
Tests get user tokens through a test-only client that this fixture adds over the Admin
API with direct access grants on; the realm file never has such a client.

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
from keycloak import KeycloakAdmin
from testcontainers.community.keycloak import KeycloakContainer

from tests.support.docker_probe import docker_unreachable

IMAGE_ENV = "OPENIT_TEST_KEYCLOAK_IMAGE"
DEFAULT_IMAGE = "quay.io/keycloak/keycloak:26.8.2"

DEPLOY_DIR = Path(__file__).resolve().parents[2] / "deploy" / "keycloak"
REALM_FILE = DEPLOY_DIR / "openit-realm.json"
PASSWORD_LIST = DEPLOY_DIR / "openit-common-passwords.txt"
# passwordBlacklist(<name>) reads <data dir>/password-blacklists/<name>.
PASSWORD_LIST_IN_CONTAINER = "/opt/keycloak/data/password-blacklists/" + PASSWORD_LIST.name

REALM = "openit"
WEB_CLIENT_ID = "openit-web"
BACKEND_CLIENT_ID = "openit-backend"
AUDIENCE_SCOPE = "openit-backend-audience"
ADMIN_GROUP = "openit-admins"
PATIENT_ROLE = "patient"
TEST_CLIENT_ID = "openit-test-direct"

# Test value of the install-time OPENIT_PUBLIC_BASE_URL. Nothing serves it: a login
# ends at a redirect to it, and the test reads the code from that redirect.
PUBLIC_BASE_URL = "https://openit.test"
REDIRECT_URI = PUBLIC_BASE_URL + "/auth/callback"

_TIMEOUT = 10.0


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


def _container(
    web_secret: str, backend_secret: str, public_base_url: str, env: Mapping[str, str]
) -> KeycloakContainer:
    container = (
        KeycloakContainer(os.environ.get(IMAGE_ENV, DEFAULT_IMAGE))
        .with_realm_import_file(str(REALM_FILE))
        .with_volume_mapping(PASSWORD_LIST, PASSWORD_LIST_IN_CONTAINER, "ro")
        .with_env("OPENIT_PUBLIC_BASE_URL", public_base_url)
        .with_env("OPENIT_WEB_CLIENT_SECRET", web_secret)
        .with_env("OPENIT_BACKEND_CLIENT_SECRET", backend_secret)
    )
    for name, value in env.items():
        container.with_env(name, value)
    return container


def _start(container: KeycloakContainer) -> None:
    """Start the container. A realm file Keycloak rejects stops the server, and the reason
    is only in its log, so a failed start carries the end of that log."""
    try:
        container.start()
    except Exception as error:
        try:
            stdout, stderr = container.get_logs()
            tail = b"\n".join((stdout + stderr).splitlines()[-15:]).decode(errors="replace")
        except Exception:
            tail = "(no log)"
        raise RuntimeError(f"Keycloak did not start:\n{tail}") from error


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
    settings (`KC_*`)."""
    web_secret = secrets.token_urlsafe(32)
    backend_secret = secrets.token_urlsafe(32)
    container = _container(web_secret, backend_secret, public_base_url, env or {})
    try:
        _start(container)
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
