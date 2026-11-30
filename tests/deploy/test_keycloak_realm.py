"""The realm in deploy/keycloak/openit-realm.json, pinned on a real Keycloak, applied
the way the install applies it (keycloak-config-cli; tests/support/keycloak.py).

Each test names the requirement or design item it pins: requirements §2, §3 (Q16, Q42,
Q83, Q85, Q87), design §4, §15.14, §15.15, §16, ruling R21, and the ASVS rows of
docs/security/asvs-5-l2.md whose evidence it is.
"""

import base64
import hashlib
import json
import re
import secrets
import time
from collections.abc import Callable
from functools import partial
from typing import Any
from urllib.parse import quote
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
ACCOUNT_CONSOLE_CLIENT_ID = "account-console"
ADMIN_CONSOLE_FLOW = "openit admin console"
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


def _web_tokens(
    keycloak: KeycloakRealm, username: str, password: str, otp_secret: str | None = None
) -> dict[str, Any]:
    """openit-web's token response for a real login: code with PKCE and the secret."""
    verifier, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        landed = _browser_login(keycloak, browser, username, password, challenge)
        if otp_secret is not None:
            sent = browser.submit(landed, "kc-otp-login-form", {"otp": totp(otp_secret)})
            landed = browser.settle(sent)
    code = callback_code(landed)
    assert code is not None, landed.text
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
    body: dict[str, Any] = exchanged.json()
    return body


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
    console = _console_url(keycloak)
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
    # A lightweight token: the built-in client's full scope puts no role in it.
    assert {"realm_access", "resource_access"}.isdisjoint(jwt_claims(access))
    return access


def _as(token: str) -> httpx.Client:
    return httpx.Client(headers={"Authorization": f"Bearer {token}"}, timeout=_TIMEOUT)


def _fail_logins(keycloak: KeycloakRealm, username: str, times: int) -> None:
    for _ in range(times):
        _refusal(partial(keycloak.user_token, username, "not the password at all"))
        time.sleep(_FAILURE_GAP_S)


# Screens in Korean only: requirements §10 (Q39).


def test_login_and_account_pages_are_korean(keycloak: KeycloakRealm) -> None:
    _, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        login = browser.get(
            f"{keycloak.realm_url}/protocol/openid-connect/auth", _authorize_params(challenge)
        )
        registration = browser.get(
            f"{keycloak.realm_url}/protocol/openid-connect/registrations",
            _authorize_params(challenge),
        )
        account = browser.get(_account_console(keycloak))
    for page in (login, registration):
        assert page.status_code == 200, page.text
        assert re.search(r"<html[^>]*\blang=\"ko\"", page.text), page.text[:300]
        labels = re.findall(r"<label[^>]*>(.*?)</label>", page.text, re.S)
        assert labels and all(re.search(r"[가-힣]", label) for label in labels), labels
    assert account.status_code == 200, account.text
    assert '"locale":"ko"' in account.text.replace(" ", ""), account.text[:500]


# The look: the login theme (docs/superpowers/specs/2026-11-30-login-theme-design.md).


def test_login_and_registration_pages_wear_the_openit_theme(keycloak: KeycloakRealm) -> None:
    """A theme Keycloak cannot find falls back to its own without a word, so the pages are
    read for the theme's sheet, and the sheet and its logos are fetched."""
    _, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        pages = [
            browser.get(f"{keycloak.realm_url}/protocol/openid-connect/{path}", params)
            for path, params in (
                ("auth", _authorize_params(challenge)),
                ("registrations", _authorize_params(challenge)),
            )
        ]
    for page in pages:
        assert page.status_code == 200, page.text
        sheets = re.findall(r'<link href="([^"]+\.css)" rel="stylesheet"', page.text)
        ours = [s for s in sheets if re.fullmatch(r"/resources/[^/]+/login/openit/css/\w+\.css", s)]
        # The parent's sheet, served through the theme, then ours last.
        assert [s.rsplit("/", 1)[1] for s in ours] == ["styles.css", "openit.css"], sheets
        assert sheets[-1] == ours[-1], sheets
        # Light only (darkMode=false); the realm's display name above the card.
        assert '<meta name="color-scheme" content="light">' in page.text
        header = re.search(r'<div id="kc-header-wrapper"[^>]*>(.*?)</div>', page.text, re.S)
        assert header is not None and header[1].strip() == "건강 문진 도우미", page.text[:2000]

        sheet = httpx.get(keycloak.url + ours[-1], timeout=_TIMEOUT)
        assert sheet.status_code == 200
        assert sheet.headers["content-type"].startswith("text/css")
        images = re.findall(r'url\("\.\./img/([\w.-]+)"\)', sheet.text)
        assert sorted(images) == ["openit-logo.png", "yonsei-seal.png"]
        for image in images:
            url = keycloak.url + ours[-1].replace("/css/openit.css", f"/img/{image}")
            fetched = httpx.get(url, timeout=_TIMEOUT)
            assert fetched.status_code == 200, url
            assert fetched.headers["content-type"] == "image/png"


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


# The admin console's own flow: Q87, item 16.


def _console_url(keycloak: KeycloakRealm) -> str:
    """The admin console's address, which is also its redirect URI."""
    return f"{keycloak.url}/admin/{keycloak.realm}/console/"


def _open_admin_console(
    keycloak: KeycloakRealm, browser: FormBrowser, **extra: str
) -> httpx.Response:
    """The authorization request the admin console sends when it opens."""
    _, challenge = pkce_pair()
    params = _authorize_params(
        challenge, client_id=ADMIN_CONSOLE_CLIENT_ID, redirect_uri=_console_url(keycloak)
    )
    return browser.settle(
        browser.get(keycloak.auth_endpoint, params | extra), stop_at=_console_url(keycloak)
    )


def _enter_password_again(
    keycloak: KeycloakRealm, browser: FormBrowser, username: str
) -> httpx.Response:
    """Open the admin console in a browser with an SSO session: it must show the login
    form, not a code. Submit the password and return the next page."""
    page = _open_admin_console(keycloak, browser)
    assert callback_code(page, _console_url(keycloak)) is None
    assert page.status_code == 200, page.text
    asked = page_forms(page.text).inputs["kc-form-login"]
    assert "password" in asked
    fields = {"username": username, "password": PASSWORD}
    sent = browser.submit(page, "kc-form-login", {k: v for k, v in fields.items() if k in asked})
    return browser.settle(sent, stop_at=_console_url(keycloak))


def test_admin_console_flow_has_no_cookie_step(keycloak: KeycloakRealm) -> None:
    """Only the admin console is bound to its own flow, which has no step that accepts
    an SSO session. The other clients keep the realm's browser flow."""
    flows = keycloak.admin.connection.raw_get(
        f"admin/realms/{keycloak.realm}/authentication/flows"
    ).json()
    [own] = [f for f in flows if f["alias"] == ADMIN_CONSOLE_FLOW]
    bound = {
        c["clientId"]: c["authenticationFlowBindingOverrides"]
        for c in keycloak.admin.get_clients()
        if c.get("authenticationFlowBindingOverrides")
    }
    assert bound == {ADMIN_CONSOLE_CLIENT_ID: {"browser": own["id"]}}
    executions = keycloak.admin.connection.raw_get(
        f"admin/realms/{keycloak.realm}/authentication/flows/{quote(ADMIN_CONSOLE_FLOW)}/executions"
    ).json()
    used = [e["providerId"] for e in executions if "providerId" in e]
    assert "auth-cookie" not in used
    assert used.count("auth-username-password-form") == 1
    assert used.count("auth-otp-form") == 2  # the admins', and everyone else's who has OTP
    assert keycloak.admin.get_realm(keycloak.realm)["browserFlow"] == "openit browser"


def test_admin_granted_during_a_session_logs_in_again_and_sets_up_otp(
    keycloak: KeycloakRealm,
) -> None:
    """The gap of item 16: someone logged in without OTP is made an admin. The live SSO
    session opens nothing at the admin console: password, then the OTP setup."""
    username = _name("promoted")
    user_id = keycloak.make_user(username, PASSWORD)

    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD)
        group = keycloak.admin.get_group_by_path("/" + ADMIN_GROUP)
        keycloak.admin.group_user_add(user_id, group["id"])

        # Silently, as the console first tries: no code.
        silent = _open_admin_console(keycloak, browser, prompt="none")
        assert "error=login_required" in silent.headers.get("location", ""), silent.text

        after = _enter_password_again(keycloak, browser, username)
        assert callback_code(after, _console_url(keycloak)) is None
        assert "kc-totp-settings-form" in page_forms(after.text).actions

        # The setup can be finished here, and the login goes on to a code.
        hidden = page_forms(after.text).hidden["kc-totp-settings-form"]
        secret = base64.b32encode(hidden["totpSecret"].encode()).decode("ascii")
        sent = browser.submit(
            after,
            "kc-totp-settings-form",
            {**hidden, "totp": totp(secret), "userLabel": "phone"},
        )
        landed = browser.settle(sent, stop_at=_console_url(keycloak))
        assert callback_code(landed, _console_url(keycloak)) is not None, landed.text

        # The account console still takes the SSO session: other clients are unchanged.
        console = _account_console(keycloak)
        _, challenge = pkce_pair()
        params = _authorize_params(
            challenge, client_id=ACCOUNT_CONSOLE_CLIENT_ID, redirect_uri=console
        )
        reused = browser.settle(browser.get(keycloak.auth_endpoint, params), stop_at=console)
        assert callback_code(reused, console) is not None, reused.text


def test_admin_with_a_session_enters_password_and_code_at_the_console(
    keycloak: KeycloakRealm,
) -> None:
    username, otp_secret = _name("again-admin"), new_otp_secret()
    keycloak.make_user(username, PASSWORD, groups=(ADMIN_GROUP,), otp_secret=otp_secret)

    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD, otp_secret)
        asked = _enter_password_again(keycloak, browser, username)
        assert callback_code(asked, _console_url(keycloak)) is None
        # A code is accepted once, so this is the next period's, within the look-ahead.
        code = totp(otp_secret, time.time() + 30)
        landed = browser.settle(
            browser.submit(asked, "kc-otp-login-form", {"otp": code}),
            stop_at=_console_url(keycloak),
        )

    assert callback_code(landed, _console_url(keycloak)) is not None, landed.text


def test_another_users_sso_session_refuses_the_console_login(
    keycloak: KeycloakRealm,
) -> None:
    """Appendix L, K24: in a browser where someone else is logged in, the admin console
    takes the admin's password and code and then refuses the login."""
    seated, admin, otp_secret = _name("seated"), _name("visiting-admin"), new_otp_secret()
    keycloak.make_user(seated, PASSWORD)
    keycloak.make_user(admin, PASSWORD, groups=(ADMIN_GROUP,), otp_secret=otp_secret)

    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, seated, PASSWORD)
        asked = _enter_password_again(keycloak, browser, admin)
        # Only the admin has OTP, so this form shows whose password was taken.
        landed = browser.settle(
            browser.submit(asked, "kc-otp-login-form", {"otp": totp(otp_secret)}),
            stop_at=_console_url(keycloak),
        )

    assert callback_code(landed, _console_url(keycloak)) is None
    assert landed.status_code == 400, landed.text
    # Keycloak's own text (ko): "authenticated as another user <name> in this session;
    # log out first". The name is the seated user's, not the admin's.
    assert "다른 사용자" in landed.text and "먼저 로그아웃" in landed.text, landed.text
    assert seated in landed.text and admin not in landed.text


# Clients and tokens: design §4, §15.14.


def test_tokens_carry_backend_audience(keycloak: KeycloakRealm) -> None:
    username = _name("aud")
    keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))

    # A web login token: authorization code with PKCE on openit-web.
    web_token = _web_tokens(keycloak, username, PASSWORD)["access_token"]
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
                "fullScopeAllowed": False,
                "defaultClientScopes": [],
                "optionalClientScopes": [],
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


def _public_client_tokens(
    keycloak: KeycloakRealm, username: str, client_id: str, redirect_uri: str
) -> dict[str, Any]:
    """A built-in console's token response for a real login: code with PKCE."""
    verifier, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        params = _authorize_params(challenge, client_id=client_id, redirect_uri=redirect_uri)
        page = browser.get(keycloak.auth_endpoint, params)
        sent = browser.submit(page, "kc-form-login", {"username": username, "password": PASSWORD})
        landed = browser.settle(sent, stop_at=redirect_uri)
    code = callback_code(landed, redirect_uri)
    assert code is not None, landed.text
    exchanged = httpx.post(
        keycloak.token_endpoint,
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
        timeout=_TIMEOUT,
    )
    assert exchanged.status_code == 200, exchanged.text
    body: dict[str, Any] = exchanged.json()
    return body


@pytest.mark.parametrize("client_id", [ACCOUNT_CONSOLE_CLIENT_ID, ADMIN_CONSOLE_CLIENT_ID])
def test_refresh_token_is_rotated_and_reuse_is_refused(
    keycloak: KeycloakRealm, client_id: str
) -> None:
    """ASVS 10.4.5 (Q87, item 6; reverses ruling R5), on the public clients that get a
    refresh token: each refresh gives a new one, and a spent one is refused and revokes
    the newest too."""
    username = _name("refresh")
    keycloak.make_user(username, PASSWORD)
    console = (
        _account_console(keycloak)
        if client_id == ACCOUNT_CONSOLE_CLIENT_ID
        else _console_url(keycloak)
    )
    first = _public_client_tokens(keycloak, username, client_id, console)["refresh_token"]

    def refresh(refresh_token: str) -> httpx.Response:
        return httpx.post(
            keycloak.token_endpoint,
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "refresh_token": refresh_token,
            },
            timeout=_TIMEOUT,
        )

    once = refresh(first)
    assert once.status_code == 200, once.text
    second = once.json()["refresh_token"]
    assert second != first
    twice = refresh(second)
    assert twice.status_code == 200, twice.text
    third = twice.json()["refresh_token"]

    reused = refresh(first)
    assert reused.status_code == 400, reused.text
    assert reused.json()["error"] == "invalid_grant"
    newest = refresh(third)
    assert newest.status_code == 400, newest.text
    assert keycloak.introspect(twice.json()["access_token"])["active"] is False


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
    assert realm["revokeRefreshToken"] is True
    assert realm["refreshTokenMaxReuse"] == 0
    assert realm["eventsEnabled"] is True
    assert realm["adminEventsEnabled"] is True

    username = _name("lifetime")
    keycloak.make_user(username, PASSWORD)
    claims = jwt_claims(keycloak.user_token(username, PASSWORD)["access_token"])
    assert claims["exp"] - claims["iat"] == 5 * 60


# Hardening found while writing the ASVS checklist: ruling R21.


def _account_console(keycloak: KeycloakRealm) -> str:
    """The account console's address, which is also its redirect URI."""
    return f"{keycloak.realm_url}/account/"


def _console_login(
    keycloak: KeycloakRealm,
    browser: FormBrowser,
    username: str,
    password: str,
    otp_secret: str | None = None,
) -> dict[str, Any]:
    """The account console's token response for a real login: code with PKCE on its own
    public client. `browser` keeps the SSO session."""
    console = _account_console(keycloak)
    verifier, challenge = pkce_pair()
    params = _authorize_params(challenge, client_id=ACCOUNT_CONSOLE_CLIENT_ID, redirect_uri=console)
    page = browser.get(keycloak.auth_endpoint, params)
    assert page.status_code == 200, page.text
    sent = browser.submit(page, "kc-form-login", {"username": username, "password": password})
    sent = browser.settle(sent, stop_at=console)
    if otp_secret is not None:
        asked = browser.submit(sent, "kc-otp-login-form", {"otp": totp(otp_secret)})
        sent = browser.settle(asked, stop_at=console)
    code = callback_code(sent, console)
    assert code is not None, sent.text
    exchanged = httpx.post(
        keycloak.token_endpoint,
        data={
            "grant_type": "authorization_code",
            "client_id": ACCOUNT_CONSOLE_CLIENT_ID,
            "code": code,
            "redirect_uri": console,
            "code_verifier": verifier,
        },
        timeout=_TIMEOUT,
    )
    assert exchanged.status_code == 200, exchanged.text
    body: dict[str, Any] = exchanged.json()
    return body


def _account_action(keycloak: KeycloakRealm, browser: FormBrowser, action: str) -> httpx.Response:
    """What the account console does to change a credential: an authorization request
    naming the action. Returns the page, or the redirect back to the console."""
    console = _account_console(keycloak)
    _, challenge = pkce_pair()
    params = _authorize_params(challenge, client_id=ACCOUNT_CONSOLE_CLIENT_ID, redirect_uri=console)
    asked = browser.get(keycloak.auth_endpoint, params | {"kc_action": action})
    return browser.settle(asked, stop_at=console)


def _age_the_login() -> None:
    """max_auth_age 0 lets an action through only in the second of the login itself."""
    time.sleep(2.1)


@pytest.mark.parametrize("action", ["UPDATE_PASSWORD", "CONFIGURE_TOTP"])
def test_credential_change_asks_for_the_password_again(
    keycloak: KeycloakRealm, action: str
) -> None:
    """ASVS 6.2.3, 7.5.1."""
    username = _name("reauth")
    keycloak.make_user(username, PASSWORD)

    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD)
        _age_the_login()
        page = _account_action(keycloak, browser, action)

    assert page.status_code == 200, page.text
    assert set(page_forms(page.text).actions) == {"kc-form-login"}
    assert "password" in page_forms(page.text).inputs["kc-form-login"]


def test_password_change_goes_through_after_the_password(keycloak: KeycloakRealm) -> None:
    """The re-authentication leads on to the action, not back to itself."""
    username = _name("changer")
    keycloak.make_user(username, PASSWORD)
    new_password = "another fifteen letters"

    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD)
        _age_the_login()
        asked = _account_action(keycloak, browser, "UPDATE_PASSWORD")
        sent = browser.submit(asked, "kc-form-login", {"password": PASSWORD})
        form = browser.settle(sent, stop_at=_account_console(keycloak))
        changed = browser.submit(
            form,
            "kc-passwd-update-form",
            {"password-new": new_password, "password-confirm": new_password},
        )
        landed = browser.settle(changed, stop_at=_account_console(keycloak))

    assert "kc_action_status=success" in landed.headers.get("location", ""), landed.text
    keycloak.user_token(username, new_password)


def test_temporary_password_is_changed_during_the_login(keycloak: KeycloakRealm) -> None:
    """Q42, Q85, ASVS 6.4.1: the forced change of the browser flow can be finished, and
    the login goes on to a code. `UPDATE_PASSWORD`'s max_auth_age 0 does not send it back
    to the password, however long the form takes."""
    username = _name("temporary")
    user_id = keycloak.make_user(username, PASSWORD)
    temporary, chosen = "temporary-password-for-you", "another fifteen letters"
    keycloak.admin.set_user_password(user_id, temporary, temporary=True)
    _, challenge = pkce_pair()

    with FormBrowser(keycloak.url) as browser:
        asked = _browser_login(keycloak, browser, username, temporary, challenge)
        assert callback_code(asked) is None
        _age_the_login()
        sent = browser.submit(
            asked,
            "kc-passwd-update-form",
            {"password-new": chosen, "password-confirm": chosen},
        )
        landed = browser.settle(sent)

    assert callback_code(landed) is not None, landed.text
    keycloak.user_token(username, chosen)
    _refusal(partial(keycloak.user_token, username, temporary))


def test_first_admin_finishes_the_totp_setup(keycloak: KeycloakRealm) -> None:
    """Q59, Q83: an admin without OTP can finish the setup the login forces, and the
    login goes on to a code."""
    username = _name("first-admin")
    user_id = keycloak.make_user(username, PASSWORD, groups=(ADMIN_GROUP,))
    _, challenge = pkce_pair()

    with FormBrowser(keycloak.url) as browser:
        asked = _browser_login(keycloak, browser, username, PASSWORD, challenge)
        assert callback_code(asked) is None
        hidden = page_forms(asked.text).hidden["kc-totp-settings-form"]
        # The page's secret is the HMAC key itself; an app shows it in base32.
        secret = base64.b32encode(hidden["totpSecret"].encode()).decode("ascii")
        _age_the_login()
        sent = browser.submit(
            asked,
            "kc-totp-settings-form",
            {**hidden, "totp": totp(secret), "userLabel": "phone"},
        )
        landed = browser.settle(sent)

    assert callback_code(landed) is not None, landed.text
    assert "otp" in {c["type"] for c in keycloak.admin.get_credentials(user_id)}


def test_removing_a_credential_asks_for_the_password_again(keycloak: KeycloakRealm) -> None:
    """ASVS 6.2.3, 7.5.1."""
    username, otp_secret = _name("remover"), new_otp_secret()
    user_id = keycloak.make_user(username, PASSWORD, otp_secret=otp_secret)
    [credential] = [c for c in keycloak.admin.get_credentials(user_id) if c["type"] == "otp"]

    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD, otp_secret)
        _age_the_login()
        page = _account_action(keycloak, browser, f"delete_credential:{credential['id']}")

    assert page.status_code == 200, page.text
    assert "password" in page_forms(page.text).inputs["kc-form-login"]


def test_recovery_codes_are_off(keycloak: KeycloakRealm) -> None:
    """ASVS 6.5.2. Naming required actions in the realm file replaces Keycloak's
    defaults, so the others are pinned too."""
    actions = keycloak.admin.connection.raw_get(
        f"admin/realms/{keycloak.realm}/authentication/required-actions"
    ).json()
    assert {a["alias"] for a in actions if a["enabled"]} == {
        "UPDATE_PROFILE",
        "VERIFY_EMAIL",
        "CONFIGURE_TOTP",
        "UPDATE_PASSWORD",
        "webauthn-register",
        "webauthn-register-passwordless",
        "VERIFY_PROFILE",
        "delete_credential",
        "idp_link",
        "update_user_locale",
    }
    assert not any(a["defaultAction"] for a in actions)
    assert {a["alias"] for a in actions if a["config"].get("max_auth_age") == "0"} == {
        "UPDATE_PASSWORD",
        "CONFIGURE_TOTP",
        "delete_credential",
    }

    username = _name("codes")
    keycloak.make_user(username, PASSWORD)
    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD)
        page = _account_action(keycloak, browser, "CONFIGURE_RECOVERY_AUTHN_CODES")
    assert "kc-recovery-codes-settings-form" not in page.text


def test_account_client_cannot_start_a_login(keycloak: KeycloakRealm) -> None:
    """ASVS 10.4.4, 10.4.6: Keycloak's built-in `account` client takes no code request,
    and every client that does take one requires PKCE S256."""
    console = _account_console(keycloak)
    _, challenge = pkce_pair()
    for sent_challenge in (None, challenge):
        with FormBrowser(keycloak.url) as browser:
            answer = browser.get(
                keycloak.auth_endpoint,
                _authorize_params(sent_challenge, client_id="account", redirect_uri=console),
            )
        assert answer.is_redirect, answer.text
        assert "error=unauthorized_client" in answer.headers["location"]

    taking_codes = {
        c["clientId"]: c["attributes"].get("pkce.code.challenge.method")
        for c in keycloak.admin.get_clients()
        if c["standardFlowEnabled"] and not c["bearerOnly"] and c["clientId"] != TEST_CLIENT_ID
    }
    assert taking_codes == {
        WEB_CLIENT_ID: "S256",
        ACCOUNT_CONSOLE_CLIENT_ID: "S256",
        ADMIN_CONSOLE_CLIENT_ID: "S256",
    }


def test_user_can_end_sessions_in_the_account_console(keycloak: KeycloakRealm) -> None:
    """The account console works without the `account` client's flow, and ending a
    session there revokes its tokens (ASVS 10.4.9)."""
    username = _name("ender")
    keycloak.make_user(username, PASSWORD)
    console = _account_console(keycloak)

    with FormBrowser(keycloak.url) as browser:
        tokens = _console_login(keycloak, browser, username, PASSWORD)
    other = keycloak.user_token(username, PASSWORD)
    headers = {
        "Authorization": f"Bearer {tokens['access_token']}",
        "Accept": "application/json",
    }
    listed = httpx.get(f"{console}sessions/devices", headers=headers, timeout=_TIMEOUT)
    assert listed.status_code == 200, listed.text
    session_id = jwt_claims(other["access_token"])["sid"]
    assert session_id in listed.text

    ended = httpx.delete(f"{console}sessions/{session_id}", headers=headers, timeout=_TIMEOUT)

    assert ended.status_code == 204, ended.text
    assert keycloak.introspect(other["access_token"])["active"] is False
    refreshed = httpx.post(
        keycloak.token_endpoint,
        data={
            "grant_type": "refresh_token",
            "client_id": TEST_CLIENT_ID,
            "refresh_token": other["refresh_token"],
        },
        timeout=_TIMEOUT,
    )
    assert refreshed.status_code == 400, refreshed.text


def test_realm_keys_are_rsa_3072_or_longer(keycloak: KeycloakRealm) -> None:
    """ASVS 11.2.3. One RS256 signing key, and no shorter RSA key beside it."""
    keys = keycloak.admin.connection.raw_get(f"admin/realms/{keycloak.realm}/keys").json()["keys"]
    signing = [k for k in keys if k["algorithm"] == "RS256"]
    assert len(signing) == 1

    published = httpx.get(
        f"{keycloak.realm_url}/protocol/openid-connect/certs", timeout=_TIMEOUT
    ).json()["keys"]
    lengths = {
        k["kid"]: len(base64.urlsafe_b64decode(k["n"] + "==")) * 8
        for k in published
        if k["kty"] == "RSA"
    }
    assert lengths
    assert all(bits >= 3072 for bits in lengths.values()), lengths
    assert [k["kid"] for k in published if k["alg"] == "RS256"] == [signing[0]["kid"]]

    username = _name("signed")
    keycloak.make_user(username, PASSWORD)
    header = keycloak.user_token(username, PASSWORD)["access_token"].split(".")[0]
    assert json.loads(base64.urlsafe_b64decode(header + "=="))["kid"] == signing[0]["kid"]


def test_token_without_the_backend_audience_is_inactive(keycloak: KeycloakRealm) -> None:
    """ASVS 9.2.3, 10.3.1: the app does not read `aud`; Keycloak's introspection as
    openit-backend refuses a token that does not name it."""
    client_id, secret = _name("elsewhere"), secrets.token_urlsafe(32)
    client_uuid = keycloak.admin.create_client(
        {
            "clientId": client_id,
            "secret": secret,
            "publicClient": False,
            "serviceAccountsEnabled": True,
            "standardFlowEnabled": False,
        }
    )
    try:
        without = keycloak.client_token(client_id, secret)["access_token"]
        assert BACKEND_CLIENT_ID not in audiences(jwt_claims(without))
        assert keycloak.introspect(without)["active"] is False

        # The control: the same client with the audience scope is accepted.
        scope = next(s for s in keycloak.admin.get_client_scopes() if s["name"] == AUDIENCE_SCOPE)
        keycloak.admin.add_client_default_client_scope(client_uuid, scope["id"], {})
        with_it = keycloak.client_token(client_id, secret)["access_token"]
        assert BACKEND_CLIENT_ID in audiences(jwt_claims(with_it))
        assert keycloak.introspect(with_it)["active"] is True
    finally:
        keycloak.admin.delete_client(client_uuid)


def test_admin_events_hold_no_credentials(keycloak: KeycloakRealm) -> None:
    """ASVS 16.2.5: admin events keep request details, with secrets masked or left out."""
    first, second = "first-unlogged-password", "second-unlogged-password"
    client_secret, otp_secret = "unlogged-client-secret-value", new_otp_secret()
    username = _name("events")
    user_id = keycloak.make_user(username, first, otp_secret=otp_secret)
    keycloak.admin.set_user_password(user_id, second, temporary=False)
    client_uuid = keycloak.admin.create_client(
        {"clientId": _name("secretive"), "secret": client_secret, "publicClient": False}
    )
    try:
        generated = keycloak.admin.generate_client_secrets(client_uuid)["value"]
    finally:
        keycloak.admin.delete_client(client_uuid)

    events = keycloak.admin.get_admin_events({"max": 200})
    written = json.dumps(events)
    # The events are there, with their representations.
    assert username in written
    assert any(e.get("resourcePath") == f"users/{user_id}/reset-password" for e in events)
    assert any(client_uuid in e.get("resourcePath", "") for e in events)
    for secret in (first, second, client_secret, generated, otp_secret):
        assert secret not in written


def test_keycloak_cookie_attributes(keycloak: KeycloakRealm) -> None:
    """The recorded exceptions to ASVS 3.3.1 to 3.3.3, and the grounds of 3.3.4: names
    and attributes are Keycloak's own, which the realm does not set."""
    username = _name("cookies")
    keycloak.make_user(username, PASSWORD)
    seen: dict[str, tuple[str, set[str]]] = {}

    class Recording(FormBrowser):
        def _keep_cookies(self, response: httpx.Response) -> httpx.Response:
            for header in response.headers.get_list("set-cookie"):
                cookie, *attributes = header.split(";")
                name, _, value = cookie.partition("=")
                if value.strip('"'):
                    seen[name] = (value.strip('"'), {a.strip().lower() for a in attributes})
            return super()._keep_cookies(response)

    with Recording(keycloak.url) as browser:
        tokens = _console_login(keycloak, browser, username, PASSWORD)

    # The one cookie that is encrypted, not only signed (ASVS 11.3.1 to 11.3.3).
    restart = seen["KC_RESTART"][0].split(".")
    assert len(restart) == 5  # a JWE
    header = json.loads(base64.urlsafe_b64decode(restart[0] + "=="))
    assert (header["alg"], header["enc"]) == ("dir", "A256GCM")

    assert set(seen) == {
        "AUTH_SESSION_ID",
        "KC_AUTH_SESSION_HASH",
        "KC_RESTART",
        "KEYCLOAK_IDENTITY",
        "KEYCLOAK_SESSION",
    }
    assert not any(name.startswith(("__Host-", "__Secure-")) for name in seen)
    for _, attributes in seen.values():
        assert {"secure", "samesite=none", "path=/realms/openit/"} <= attributes
    assert {name for name, (_, attributes) in seen.items() if "httponly" in attributes} == {
        "AUTH_SESSION_ID",
        "KC_RESTART",
        "KEYCLOAK_IDENTITY",
    }
    # The two that scripts can read hold only a hash of the session ID.
    digest = hashlib.sha384(jwt_claims(tokens["access_token"])["sid"].encode()).digest()
    assert seen["KEYCLOAK_SESSION"][0] == base64.urlsafe_b64encode(digest).decode()
    assert seen["KC_AUTH_SESSION_HASH"][0] == base64.b64encode(digest).decode()


def test_our_clients_have_only_the_scopes_they_need(keycloak: KeycloakRealm) -> None:
    """ASVS 10.4.11. The app reads `sub` and the realm roles of a web token, nothing
    else. (API-key clients: adapters/keycloak/test_provider.py.)"""
    # openit-backend also holds Keycloak's built-in `service_account` scope, which the
    # realm file does not name: config-cli creates the client through the Admin API, where
    # Keycloak 26.8.2 gives it to a client with a service account (`--import-realm` did
    # not). Accepted: what it maps (pinned below) is the client's own ID and the caller's
    # host and address, into this client's own tokens, and no role.
    for client_id, default in (
        (WEB_CLIENT_ID, {"basic", "roles", AUDIENCE_SCOPE}),
        (BACKEND_CLIENT_ID, {"basic", "roles", "kc-admin-api", "service_account"}),
    ):
        client_uuid = keycloak.admin.get_client_id(client_id)
        assert client_uuid is not None
        client = keycloak.admin.get_client(client_uuid)
        assert set(client["defaultClientScopes"]) == default, client_id
        assert client["optionalClientScopes"] == [], client_id

    # Q87, item 14: of the user's roles, only `patient` can reach a web token.
    web_uuid = keycloak.admin.get_client_id(WEB_CLIENT_ID)
    assert web_uuid is not None
    assert keycloak.admin.get_client(web_uuid)["fullScopeAllowed"] is False
    mapped = keycloak.admin.connection.raw_get(
        f"admin/realms/{keycloak.realm}/clients/{web_uuid}/scope-mappings"
    ).json()
    assert [r["name"] for r in mapped["realmMappings"]] == [PATIENT_ROLE]
    assert mapped.get("clientMappings", {}) == {}

    [added] = [s for s in keycloak.admin.get_client_scopes() if s["name"] == "service_account"]
    assert {m["config"]["claim.name"] for m in added["protocolMappers"]} == {
        "client_id",
        "clientHost",
        "clientAddress",
    }

    # openit-backend keeps full scope, of a service account that holds only what the
    # backend uses (`query-groups` comes with `view-users`).
    backend = jwt_claims(
        keycloak.client_token(BACKEND_CLIENT_ID, keycloak.backend_client_secret)["access_token"]
    )
    assert "realm_access" not in backend
    assert set(backend["resource_access"]) == {"realm-management"}
    assert set(backend["resource_access"]["realm-management"]["roles"]) == {
        "create-client",
        "manage-clients",
        "view-users",
        "query-users",
        "query-groups",
    }


def _scope_mapped_roles(keycloak: KeycloakRealm, owner: str) -> set[str]:
    """The role scope mappings of a client or client scope (`owner` is its Admin REST
    path), as `realm:<role>` and `<client>:<role>`."""
    mapped = keycloak.admin.connection.raw_get(
        f"admin/realms/{keycloak.realm}/{owner}/scope-mappings"
    ).json()
    roles = {f"realm:{role['name']}" for role in mapped.get("realmMappings", [])}
    for client_id, entry in mapped.get("clientMappings", {}).items():
        roles |= {f"{client_id}:{role['name']}" for role in entry["mappings"]}
    return roles


def test_only_these_clients_can_carry_admin_roles(keycloak: KeycloakRealm) -> None:
    """Q87, item 16 holds while no browser login without the admin console's own flow
    gives a token that acts as admin. A role reaches a token through full scope or a role
    scope mapping, of the client or of a client scope; all of them are listed here."""
    clients = [c for c in keycloak.admin.get_clients() if c["clientId"] != TEST_CLIENT_ID]
    assert {c["clientId"] for c in clients if c["fullScopeAllowed"]} == {
        "admin-cli",  # no login: no code flow, no password grant
        BACKEND_CLIENT_ID,  # no login: its own service account
        ADMIN_CONSOLE_CLIENT_ID,  # the flow without a cookie step
    }
    by_client = {
        c["clientId"]: roles
        for c in clients
        if (roles := _scope_mapped_roles(keycloak, f"clients/{c['id']}"))
    }
    assert by_client == {
        WEB_CLIENT_ID: {f"realm:{PATIENT_ROLE}"},
        ACCOUNT_CONSOLE_CLIENT_ID: {"account:manage-account", "account:view-groups"},
    }
    by_client_scope = {
        s["name"]: roles
        for s in keycloak.admin.get_client_scopes()
        if (roles := _scope_mapped_roles(keycloak, f"client-scopes/{s['id']}"))
    }
    assert by_client_scope == {"offline_access": {"realm:offline_access"}}


def test_web_token_carries_the_patient_role_and_nothing_else(keycloak: KeycloakRealm) -> None:
    """ASVS 10.4.11 (Q87, item 14). The user also has the default roles, the account
    ones among them; none reaches the token. Introspection still gives the roles now."""
    username = _name("narrow")
    user_id = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,))
    assert {PATIENT_ROLE, "uma_authorization"} <= _effective_realm_roles(keycloak, user_id)
    tokens = _web_tokens(keycloak, username, PASSWORD)

    claims = jwt_claims(tokens["access_token"])
    assert claims["aud"] == BACKEND_CLIENT_ID
    assert claims["realm_access"] == {"roles": [PATIENT_ROLE]}
    assert claims["scope"].split() == ["openid"]
    # No account roles, profile, email, origins or other claim.
    assert set(claims) == {
        "aud",
        "auth_time",
        "azp",
        "exp",
        "iat",
        "iss",
        "jti",
        "realm_access",
        "scope",
        "sid",
        "sub",
        "typ",
    }

    def roles_now() -> list[str]:
        seen = keycloak.introspect(tokens["access_token"])
        assert seen["active"] is True
        assert "resource_access" not in seen
        roles: list[str] = seen.get("realm_access", {}).get("roles", [])
        return roles

    patient = keycloak.admin.get_realm_role(PATIENT_ROLE)
    assert roles_now() == [PATIENT_ROLE]
    keycloak.admin.delete_realm_roles_of_user(user_id, [patient])
    assert roles_now() == []
    keycloak.admin.assign_realm_roles(user_id, [patient])
    assert roles_now() == [PATIENT_ROLE]

    # A refresh does not widen the token.
    refreshed = httpx.post(
        keycloak.token_endpoint,
        data={"grant_type": "refresh_token", "refresh_token": tokens["refresh_token"]},
        auth=(WEB_CLIENT_ID, keycloak.web_client_secret),
        timeout=_TIMEOUT,
    )
    assert refreshed.status_code == 200, refreshed.text
    again = jwt_claims(refreshed.json()["access_token"])
    assert again["realm_access"] == {"roles": [PATIENT_ROLE]}
    assert "resource_access" not in again


# The paths of the account API's credentials, with and without the version segment and a
# trailing slash, and what Keycloak 26.8.2 answers to a DELETE there. The phase 7 proxy
# block covers all four (ruling R23), the one that answers 404 today included.
_CREDENTIAL_PATHS = (
    ("credentials/{id}", 204),
    ("credentials/{id}/", 204),
    ("v1alpha1/credentials/{id}", 204),
    ("v1alpha1/credentials/{id}/", 404),
)


@pytest.mark.parametrize(("path", "status"), _CREDENTIAL_PATHS)
def test_account_rest_removes_otp_without_reauthentication(
    keycloak: KeycloakRealm, path: str, status: int
) -> None:
    """A gap the checklist records (ASVS 7.5.1): max_auth_age covers the account
    console's own screens, not Keycloak's account REST API. Phase 7 blocks the request
    at the proxy. The password cannot be changed or removed this way (ASVS 6.2.3).
    If this fails after a Keycloak upgrade, update the checklist row."""
    username, otp_secret = _name("rest"), new_otp_secret()
    user_id = keycloak.make_user(username, PASSWORD, otp_secret=otp_secret)
    console = _account_console(keycloak)
    with FormBrowser(keycloak.url) as browser:
        tokens = _console_login(keycloak, browser, username, PASSWORD, otp_secret)
    _age_the_login()
    headers = {"Authorization": f"Bearer {tokens['access_token']}", "Accept": "application/json"}
    stored = {c["type"]: c["id"] for c in keycloak.admin.get_credentials(user_id)}

    changed = httpx.post(
        f"{console}credentials/password",
        headers=headers,
        json={"newPassword": "another fifteen letters"},
        timeout=_TIMEOUT,
    )
    assert changed.status_code in (404, 405), changed.text
    removed = httpx.delete(
        f"{console}credentials/{stored['password']}", headers=headers, timeout=_TIMEOUT
    )
    assert removed.status_code == 400, removed.text

    otp = httpx.delete(console + path.format(id=stored["otp"]), headers=headers, timeout=_TIMEOUT)
    assert otp.status_code == status, otp.text
    left = {c["type"] for c in keycloak.admin.get_credentials(user_id)}
    assert left == ({"password"} if status == 204 else {"password", "otp"})


def test_disabling_keeps_the_sso_session_and_deleting_ends_it(keycloak: KeycloakRealm) -> None:
    """The grounds of ASVS 7.4.2. A disabled account is refused at once, but its session
    comes back if it is enabled again, so the operator ends the sessions too."""
    disabled = keycloak.make_user(_name("disabled"), PASSWORD)
    username = keycloak.admin.get_user(disabled)["username"]
    tokens = keycloak.user_token(username, PASSWORD)

    def refresh(refresh_token: str) -> httpx.Response:
        return httpx.post(
            keycloak.token_endpoint,
            data={
                "grant_type": "refresh_token",
                "client_id": TEST_CLIENT_ID,
                "refresh_token": refresh_token,
            },
            timeout=_TIMEOUT,
        )

    keycloak.admin.update_user(disabled, {"enabled": False})
    assert refresh(tokens["refresh_token"]).status_code == 400
    assert keycloak.introspect(tokens["access_token"])["active"] is False
    keycloak.admin.update_user(disabled, {"enabled": True})
    back = refresh(tokens["refresh_token"])
    assert back.status_code == 200, back.text
    # Ending the user's sessions is what closes it for good. The newest token is unused,
    # so its refusal is the logout's doing, not rotation's.
    keycloak.admin.user_logout(disabled)
    assert refresh(back.json()["refresh_token"]).status_code == 400

    deleted_name = _name("deleted")
    deleted = keycloak.make_user(deleted_name, PASSWORD)
    tokens = keycloak.user_token(deleted_name, PASSWORD)
    keycloak.admin.delete_user(deleted)
    assert refresh(tokens["refresh_token"]).status_code == 400
    assert keycloak.introspect(tokens["access_token"])["active"] is False


def test_no_client_turns_on_token_encryption(keycloak: KeycloakRealm) -> None:
    """ASVS 11.3.1 to 11.3.3. Keycloak offers RSA1_5, a weak padding, as a client's
    choice for encrypting what it sends that client; no client chooses any encryption,
    and the realm's only encryption keys are AES and RSA-OAEP."""
    chosen = {
        (c["clientId"], name)
        for c in keycloak.admin.get_clients()
        for name in c["attributes"]
        if "encrypt" in name.lower() and c["clientId"] != TEST_CLIENT_ID
    }
    assert chosen == set()
    keys = keycloak.admin.connection.raw_get(f"admin/realms/{keycloak.realm}/keys").json()["keys"]
    assert {k["algorithm"] for k in keys if k["use"] == "ENC"} == {"AES", "RSA-OAEP"}


def test_account_api_rejects_the_web_token(keycloak: KeycloakRealm) -> None:
    """ASVS 10.4.11 (Q87, item 14): the token holds no account role, so the account API
    neither reads with it nor ends sessions or removes credentials."""
    username, otp_secret = _name("narrowed"), new_otp_secret()
    user_id = keycloak.make_user(username, PASSWORD, roles=(PATIENT_ROLE,), otp_secret=otp_secret)
    token = _web_tokens(keycloak, username, PASSWORD, otp_secret)["access_token"]

    [otp] = [c for c in keycloak.admin.get_credentials(user_id) if c["type"] == "otp"]
    account = _account_console(keycloak)
    with httpx.Client(
        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
        timeout=_TIMEOUT,
    ) as api:
        read = api.get(f"{account}sessions/devices")
        assert read.status_code == 401, read.text
        for path in ("credentials", "v1alpha1/credentials"):
            removed = api.delete(f"{account}{path}/{otp['id']}")
            assert removed.status_code == 401, removed.text
        ended = api.delete(f"{account}sessions", params={"current": "true"})
        assert ended.status_code == 401, ended.text
    assert keycloak.introspect(token)["active"] is True
    assert "otp" in {c["type"] for c in keycloak.admin.get_credentials(user_id)}


def test_reauthentication_asks_an_otp_user_for_the_code(keycloak: KeycloakRealm) -> None:
    """ADR 0010: with a live SSO session, the app's `prompt=login` asks a user who has
    OTP for the password and then the code again."""
    username, otp_secret = _name("again"), new_otp_secret()
    keycloak.make_user(username, PASSWORD, otp_secret=otp_secret)
    _, challenge = pkce_pair()
    with FormBrowser(keycloak.url) as browser:
        _console_login(keycloak, browser, username, PASSWORD, otp_secret)
        page = browser.get(
            keycloak.auth_endpoint, _authorize_params(challenge) | {"prompt": "login"}
        )
        assert page.status_code == 200, page.text
        sent = browser.settle(browser.submit(page, "kc-form-login", {"password": PASSWORD}))

    assert callback_code(sent) is None
    assert "kc-otp-login-form" in page_forms(sent.text).actions
