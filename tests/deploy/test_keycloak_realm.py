"""The realm in deploy/keycloak/openit-realm.json, pinned on a real Keycloak.

Each test names the requirement or design item it pins: requirements §2, §3 (Q16, Q42,
Q83, Q85), design §4, §15.14, §15.15, §16, and ruling R5.
"""

import json
import secrets
import time
from collections.abc import Callable
from functools import partial
from typing import Any
from uuid import uuid4

import httpx
import pytest
import requests

from tests.support.keycloak import (
    ADMIN_GROUP,
    AUDIENCE_SCOPE,
    BACKEND_CLIENT_ID,
    PATIENT_ROLE,
    PUBLIC_BASE_URL,
    REDIRECT_URI,
    TEST_CLIENT_ID,
    WEB_CLIENT_ID,
    FormBrowser,
    KeycloakRealm,
    audiences,
    callback_code,
    jwt_claims,
    new_otp_secret,
    page_forms,
    pkce_pair,
    totp,
)

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
ADMIN_CONSOLE_CLIENT_ID = "security-admin-console"
# Keycloak locks for a minute on two failures closer together than this (its default
# quickLoginCheckMilliSeconds, 1000), so the brute-force tests pace their failures.
_FAILURE_GAP_S = 1.2
_TIMEOUT = 10.0


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


def _authorize_params(
    challenge: str | None,
    method: str = "S256",
    *,
    client_id: str = WEB_CLIENT_ID,
    redirect_uri: str = REDIRECT_URI,
) -> dict[str, str]:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "openid",
        "state": secrets.token_urlsafe(16),
    }
    if challenge is not None:
        params |= {"code_challenge": challenge, "code_challenge_method": method}
    return params


def _browser_login(
    keycloak: KeycloakRealm,
    browser: FormBrowser,
    username: str,
    password: str,
    challenge: str,
    *,
    client_id: str = WEB_CLIENT_ID,
    redirect_uri: str = REDIRECT_URI,
) -> httpx.Response:
    """Fill in the login form of a client's login, by default openit-web's, and return
    where it lands."""
    params = _authorize_params(challenge, client_id=client_id, redirect_uri=redirect_uri)
    page = browser.get(keycloak.auth_endpoint, params)
    assert page.status_code == 200, page.text
    sent = browser.submit(page, "kc-form-login", {"username": username, "password": password})
    return browser.settle(sent)


def _register(keycloak: KeycloakRealm, username: str, password: str) -> httpx.Response:
    """Sign up through the real registration form; return where it lands."""
    _, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        page = browser.get(
            f"{keycloak.realm_url}/protocol/openid-connect/registrations",
            _authorize_params(challenge),
        )
        assert page.status_code == 200, page.text
        sent = browser.submit(
            page,
            "kc-register-form",
            {"username": username, "password": password, "password-confirm": password},
        )
        return browser.settle(sent)


def _user_id(keycloak: KeycloakRealm, username: str) -> str:
    user_id = keycloak.admin.get_user_id(username)
    assert user_id is not None
    return user_id


def _effective_realm_roles(keycloak: KeycloakRealm, user_id: str) -> set[str]:
    return {r["name"] for r in keycloak.admin.get_composite_realm_roles_of_user(user_id)}


def _refusal(call: Callable[[], object]) -> dict[str, Any]:
    with pytest.raises(httpx.HTTPStatusError) as refused:
        call()
    body: dict[str, Any] = refused.value.response.json()
    return body


def _admin_token(keycloak: KeycloakRealm, username: str, password: str, otp_secret: str) -> str:
    """An openit-realm admin's token, got the way Keycloak's admin console gets one:
    browser login with password and OTP, then the code with PKCE."""
    console = f"{keycloak.url}/admin/{keycloak.realm}/console/"
    verifier, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        asked = _browser_login(
            keycloak,
            browser,
            username,
            password,
            challenge,
            client_id=ADMIN_CONSOLE_CLIENT_ID,
            redirect_uri=console,
        )
        sent = browser.submit(asked, "kc-otp-login-form", {"otp": totp(otp_secret)})
    code = callback_code(sent, console)
    assert code is not None, sent.text
    exchanged = httpx.post(
        keycloak.token_endpoint,
        data={
            "grant_type": "authorization_code",
            "client_id": ADMIN_CONSOLE_CLIENT_ID,
            "code": code,
            "redirect_uri": console,
            "code_verifier": verifier,
        },
        timeout=_TIMEOUT,
    )
    assert exchanged.status_code == 200, exchanged.text
    access: str = exchanged.json()["access_token"]
    return access


def _as(token: str) -> httpx.Client:
    return httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=_TIMEOUT)


def _fail_logins(keycloak: KeycloakRealm, username: str, times: int) -> None:
    for _ in range(times):
        _refusal(partial(keycloak.user_token, username, "not the password at all"))
        time.sleep(_FAILURE_GAP_S)


# Signup and approval: requirements §2, §3; design §4, §15.14.


def test_username_password_signup_can_log_in(keycloak: KeycloakRealm) -> None:
    username = _name("signup")
    _, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        page = browser.get(
            f"{keycloak.realm_url}/protocol/openid-connect/registrations",
            _authorize_params(challenge),
        )
        assert page.status_code == 200, page.text
        visible = set(page_forms(page.text).inputs["kc-register-form"])
        # Username and password only: the profile asks for no email or name.
        assert {"email", "firstName", "lastName"}.isdisjoint(visible)
        assert {"username", "password", "password-confirm"} <= visible
        sent = browser.submit(
            page,
            "kc-register-form",
            {"username": username, "password": PASSWORD, "password-confirm": PASSWORD},
        )
        landed = browser.settle(sent)

    assert callback_code(landed) is not None, landed.text
    token = keycloak.user_token(username, PASSWORD)
    assert jwt_claims(token["access_token"])["sub"] == _user_id(keycloak, username)
    # Login events are stored (design §4).
    events = keycloak.admin.get_events({"type": "REGISTER", "user": _user_id(keycloak, username)})
    assert events


def test_new_user_has_no_patient_role(keycloak: KeycloakRealm) -> None:
    username = _name("newcomer")
    assert callback_code(_register(keycloak, username, PASSWORD)) is not None

    roles = _effective_realm_roles(keycloak, _user_id(keycloak, username))
    assert PATIENT_ROLE not in roles
    assert "offline_access" not in roles
    token = keycloak.user_token(username, PASSWORD)
    assert PATIENT_ROLE not in keycloak.introspect(token["access_token"])["realm_access"]["roles"]


# Password policy: design §15.15.


def test_password_policy_rejects_short_and_blacklisted(keycloak: KeycloakRealm) -> None:
    username = _name("policy")
    user_id = keycloak.make_user(username, PASSWORD)

    def reset(password: str) -> requests.Response:
        return keycloak.admin.connection.raw_put(
            f"admin/realms/{keycloak.realm}/users/{user_id}/reset-password",
            data=json.dumps({"type": "password", "value": password, "temporary": False}),
        )

    too_short = reset("fourteen-chars")
    assert too_short.status_code == 400
    assert too_short.json()["error"] == "invalidPasswordMinLengthMessage"
    blacklisted = reset("Password1234567")  # fifteen characters, on the list in any case
    assert blacklisted.status_code == 400
    assert blacklisted.json()["error"] == "invalidPasswordBlacklistedMessage"
    own_name = reset(username)
    assert own_name.status_code == 400
    assert own_name.json()["error"] == "invalidPasswordNotUsernameMessage"
    assert reset("fifteen-chars-ok!").status_code == 204
    reused = reset(PASSWORD)  # one of the last three
    assert reused.status_code == 400
    assert reused.json()["error"] == "invalidPasswordHistoryMessage"


def test_registration_form_applies_the_policy(keycloak: KeycloakRealm) -> None:
    username = _name("weak")
    landed = _register(keycloak, username, "password1234567")

    assert callback_code(landed) is None
    assert keycloak.admin.get_user_id(username) is None


# Lockout: design §4.


def test_brute_force_locks_after_five(keycloak: KeycloakRealm) -> None:
    username = _name("locked")
    user_id = keycloak.make_user(username, PASSWORD)

    _fail_logins(keycloak, username, 4)
    keycloak.user_token(username, PASSWORD)  # four failures do not lock

    _fail_logins(keycloak, username, 5)
    refused = _refusal(partial(keycloak.user_token, username, PASSWORD))
    assert refused["error"] == "invalid_grant"
    status = keycloak.admin.connection.raw_get(
        f"admin/realms/{keycloak.realm}/attack-detection/brute-force/users/{user_id}"
    ).json()
    assert status["disabled"] is True


# Admins: requirements §2, §3 (Q42, Q83, Q85); design §15.8, §15.9, §16.


def test_admin_needs_totp_setup(keycloak: KeycloakRealm) -> None:
    admin_name, patient_name = _name("admin"), _name("plain")
    keycloak.make_user(admin_name, PASSWORD, groups=(ADMIN_GROUP,))
    keycloak.make_user(patient_name, PASSWORD, roles=(PATIENT_ROLE,))

    with FormBrowser(keycloak.url) as browser:
        _, challenge = pkce_pair()
        plain = _browser_login(keycloak, browser, patient_name, PASSWORD, challenge)
    assert callback_code(plain) is not None, plain.text

    with FormBrowser(keycloak.url) as browser:
        _, challenge = pkce_pair()
        admin = _browser_login(keycloak, browser, admin_name, PASSWORD, challenge)
    assert callback_code(admin) is None
    assert admin.status_code == 200
    # Keycloak's OTP setup page (required action CONFIGURE_TOTP), not a finished login.
    assert "kc-totp-settings-form" in page_forms(admin.text).actions

    # The password grant shows no OTP page. No client of the realm file allows it...
    offering = {
        c["clientId"] for c in keycloak.admin.get_clients() if c["directAccessGrantsEnabled"]
    }
    assert offering == {TEST_CLIENT_ID}
    # ...and on a client that does, here the test-only one, an admin without OTP still
    # gets no token, while a plain patient does.
    keycloak.user_token(patient_name, PASSWORD)
    # Keycloak 26.8.2 answers 500 unknown_error here (the required OTP is not set up).
    with pytest.raises(httpx.HTTPStatusError):
        keycloak.user_token(admin_name, PASSWORD)


def test_admin_with_otp_finishes_login_after_the_code(keycloak: KeycloakRealm) -> None:
    admin_name, otp_secret = _name("otp-admin"), new_otp_secret()
    keycloak.make_user(admin_name, PASSWORD, groups=(ADMIN_GROUP,), otp_secret=otp_secret)

    with FormBrowser(keycloak.url) as browser:
        _, challenge = pkce_pair()
        asked = _browser_login(keycloak, browser, admin_name, PASSWORD, challenge)
        assert "kc-otp-login-form" in page_forms(asked.text).actions
        landed = browser.settle(
            browser.submit(asked, "kc-otp-login-form", {"otp": totp(otp_secret)})
        )
    assert callback_code(landed) is not None, landed.text


def test_admin_can_grant_revoke_unlock_and_set_temporary_password(
    keycloak: KeycloakRealm,
) -> None:
    admin_name, otp_secret = _name("approver"), new_otp_secret()
    admin_id = keycloak.make_user(
        admin_name, PASSWORD, groups=(ADMIN_GROUP,), otp_secret=otp_secret
    )
    patient_name = _name("applicant")
    patient_id = keycloak.make_user(patient_name, PASSWORD)
    users = f"{keycloak.admin_url}/users"

    with _as(_admin_token(keycloak, admin_name, PASSWORD, otp_secret)) as http:
        # Approve: the realm role list is visible (view-realm) and the role can be granted.
        roles = http.get(f"{keycloak.admin_url}/roles")
        assert roles.status_code == 200
        patient = next(r for r in roles.json() if r["name"] == PATIENT_ROLE)
        granted = http.post(f"{users}/{patient_id}/role-mappings/realm", json=[patient])
        assert granted.status_code == 204
        assert PATIENT_ROLE in _effective_realm_roles(keycloak, patient_id)

        # Revoke.
        revoked = http.request(
            "DELETE", f"{users}/{patient_id}/role-mappings/realm", json=[patient]
        )
        assert revoked.status_code == 204
        assert PATIENT_ROLE not in _effective_realm_roles(keycloak, patient_id)

        # Unlock after a lockout.
        _fail_logins(keycloak, patient_name, 5)
        _refusal(partial(keycloak.user_token, patient_name, PASSWORD))
        unlocked = http.delete(
            f"{keycloak.admin_url}/attack-detection/brute-force/users/{patient_id}"
        )
        assert unlocked.status_code == 204
        keycloak.user_token(patient_name, PASSWORD)

        # Temporary password (Q42), which must be changed at the next login (Q85).
        temporary = "temporary-password-for-you"
        reset = http.put(
            f"{users}/{patient_id}/reset-password",
            json={"type": "password", "value": temporary, "temporary": True},
        )
        assert reset.status_code == 204
    refused = _refusal(partial(keycloak.user_token, patient_name, temporary))
    assert refused["error_description"] == "Account is not fully set up"

    # The admin events record who reset the password (Q85).
    events = keycloak.admin.get_admin_events({"resourcePath": f"users/{patient_id}/reset-password"})
    assert any(e["authDetails"]["userId"] == admin_id for e in events)


def test_admin_cannot_impersonate_or_gain_realm_admin(keycloak: KeycloakRealm) -> None:
    admin_name, otp_secret = _name("escalator"), new_otp_secret()
    admin_id = keycloak.make_user(
        admin_name, PASSWORD, groups=(ADMIN_GROUP,), otp_secret=otp_secret
    )
    patient_id = keycloak.make_user(_name("target"), PASSWORD)
    management = keycloak.admin.get_client_id("realm-management")
    assert management is not None
    powerful = [
        keycloak.admin.get_client_role(management, name)
        for name in ("realm-admin", "impersonation", "manage-realm")
    ]
    users = f"{keycloak.admin_url}/users"

    with _as(_admin_token(keycloak, admin_name, PASSWORD, otp_secret)) as http:
        assert http.post(f"{users}/{patient_id}/impersonation").status_code == 403
        for user_id in (admin_id, patient_id):
            for role in powerful:
                mapped = http.post(
                    f"{users}/{user_id}/role-mappings/clients/{management}", json=[role]
                )
                assert mapped.status_code == 403, role["name"]
        changed = http.put(keycloak.admin_url, json={"bruteForceProtected": False})
        assert changed.status_code == 403

    held = {
        r["name"] for r in keycloak.admin.get_composite_client_roles_of_user(admin_id, management)
    }
    assert held == {"manage-users", "view-users", "query-users", "view-realm", "query-groups"}


# Clients and tokens: design §4, §15.14, ruling R5.


def test_tokens_carry_backend_audience(keycloak: KeycloakRealm) -> None:
    username = _name("aud")
    keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))

    # A web login token: authorization code with PKCE on openit-web.
    verifier, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        code = callback_code(_browser_login(keycloak, browser, username, PASSWORD, challenge))
    assert code is not None
    exchanged = httpx.post(
        keycloak.token_endpoint,
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": REDIRECT_URI,
            "code_verifier": verifier,
        },
        auth=(WEB_CLIENT_ID, keycloak.web_client_secret),
        timeout=_TIMEOUT,
    )
    assert exchanged.status_code == 200, exchanged.text
    web_token = exchanged.json()["access_token"]
    assert BACKEND_CLIENT_ID in audiences(jwt_claims(web_token))
    seen = keycloak.introspect(web_token)
    assert seen["active"] is True
    assert PATIENT_ROLE in seen["realm_access"]["roles"]

    # An API key token: a key client made the way the backend will make it.
    backend_token = keycloak.client_token(BACKEND_CLIENT_ID, keycloak.backend_client_secret)
    assert "kc-admin-api" in backend_token["scope"].split()
    with _as(backend_token["access_token"]) as backend:
        made = backend.post(
            f"{keycloak.admin_url}/clients",
            json={
                "clientId": _name("key"),
                "enabled": True,
                "publicClient": False,
                "serviceAccountsEnabled": True,
                "standardFlowEnabled": False,
                "implicitFlowEnabled": False,
                "directAccessGrantsEnabled": False,
                "protocol": "openid-connect",
            },
        )
        assert made.status_code == 201, made.text
        key_uuid = made.headers["location"].rsplit("/", 1)[1]
        scopes = backend.get(f"{keycloak.admin_url}/client-scopes")
        assert scopes.status_code == 200
        scope_id = next(s["id"] for s in scopes.json() if s["name"] == AUDIENCE_SCOPE)
        attached = backend.put(
            f"{keycloak.admin_url}/clients/{key_uuid}/default-client-scopes/{scope_id}"
        )
        assert attached.status_code == 204
        key = backend.get(f"{keycloak.admin_url}/clients/{key_uuid}").json()
        secret = backend.get(f"{keycloak.admin_url}/clients/{key_uuid}/client-secret").json()
        key_token = keycloak.client_token(key["clientId"], secret["value"])["access_token"]
        assert BACKEND_CLIENT_ID in audiences(jwt_claims(key_token))
        assert keycloak.introspect(key_token)["active"] is True
        assert backend.delete(f"{keycloak.admin_url}/clients/{key_uuid}").status_code == 204

        # Least privilege: the backend reads users but does not grant roles.
        user_id = _user_id(keycloak, username)
        assert backend.get(f"{keycloak.admin_url}/users/{user_id}").status_code == 200
        patient = keycloak.admin.get_realm_role(PATIENT_ROLE)
        denied = backend.post(
            f"{keycloak.admin_url}/users/{user_id}/role-mappings/realm", json=[patient]
        )
        assert denied.status_code == 403


def test_web_client_requires_pkce_s256(keycloak: KeycloakRealm) -> None:
    with FormBrowser(keycloak.url) as browser:
        for params in (_authorize_params(None), _authorize_params("plain-challenge", "plain")):
            refused = browser.get(keycloak.auth_endpoint, params)
            assert refused.is_redirect
            assert refused.headers["location"].startswith(REDIRECT_URI)
            assert "error=invalid_request" in refused.headers["location"]


def test_refresh_token_is_not_rotated(keycloak: KeycloakRealm) -> None:
    username = _name("refresh")
    keycloak.make_user(username, PASSWORD)
    refresh_token = keycloak.user_token(username, PASSWORD)["refresh_token"]

    for _ in range(2):
        refreshed = httpx.post(
            keycloak.token_endpoint,
            data={
                "grant_type": "refresh_token",
                "client_id": TEST_CLIENT_ID,
                "refresh_token": refresh_token,
            },
            timeout=_TIMEOUT,
        )
        assert refreshed.status_code == 200, refreshed.text


def test_install_values_come_from_environment(keycloak: KeycloakRealm) -> None:
    for client_id, secret in (
        (WEB_CLIENT_ID, keycloak.web_client_secret),
        (BACKEND_CLIENT_ID, keycloak.backend_client_secret),
    ):
        client_uuid = keycloak.admin.get_client_id(client_id)
        assert client_uuid is not None
        assert keycloak.admin.get_client_secrets(client_uuid)["value"] == secret
    web_uuid = keycloak.admin.get_client_id(WEB_CLIENT_ID)
    assert web_uuid is not None
    web = keycloak.admin.get_client(web_uuid)
    assert web["redirectUris"] == [REDIRECT_URI]
    assert web["webOrigins"] == [PUBLIC_BASE_URL]


def test_session_lifetimes_and_event_storage(keycloak: KeycloakRealm) -> None:
    realm = keycloak.admin.get_realm(keycloak.realm)
    assert realm["ssoSessionIdleTimeout"] == 30 * 60
    assert realm["ssoSessionMaxLifespan"] == 12 * 60 * 60
    assert realm["accessTokenLifespan"] == 5 * 60
    assert realm["revokeRefreshToken"] is False
    assert realm["eventsEnabled"] is True
    assert realm["adminEventsEnabled"] is True

    username = _name("lifetime")
    keycloak.make_user(username, PASSWORD)
    claims = jwt_claims(keycloak.user_token(username, PASSWORD)["access_token"])
    assert claims["exp"] - claims["iat"] == 5 * 60
