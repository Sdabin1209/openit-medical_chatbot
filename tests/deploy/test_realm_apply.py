"""Applying the realm with keycloak-config-cli, the only way the install applies it, and
the master realm's address, content policy, events and lockout after it.

Keycloak runs as the bundle runs it (phase 7 part 2 design §7): `start`, no
`--import-realm`, a public hostname behind a proxy, and one master-realm service account
from `KC_BOOTSTRAP_ADMIN_CLIENT_ID/SECRET`, which is all config-cli and these tests log in
with. Its DB is Keycloak's own file DB; the bundle's tests use PostgreSQL. What the realm
then does is pinned by test_keycloak_realm.py.
"""

import json
import re
import secrets
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import quote
from uuid import uuid4

import httpx
import pytest
from keycloak import KeycloakAdmin

from tests.support.keycloak import (
    ADMIN_GROUP,
    AUDIENCE_SCOPE,
    AUTH_DOMAIN,
    BACKEND_CLIENT_ID,
    CONFIG_CLIENT_ID,
    PATIENT_ROLE,
    PUBLIC_BASE_URL,
    REALM,
    REALM_FILE,
    SCREEN_POLICY,
    WEB_CLIENT_ID,
    ApplyError,
    BundleKeycloak,
    apply_realm_file,
    bundle_keycloak,
    jwt_claims,
    new_otp_secret,
    set_master_url,
)

pytestmark = pytest.mark.integration

PASSWORD = "correct horse battery staple"
ADMIN_CONSOLE_CLIENT_ID = "security-admin-console"
# The id the realm file gives the admin console's flow, and binds the client to.
ADMIN_CONSOLE_FLOW_ID = "ce6d1962-bec3-49d3-9cd8-366c14eda0f0"
ADMIN_CONSOLE_FLOW = "openit admin console"
# The realm's own bindings: the web login and the password grant, both with admin OTP (Q83).
BOUND_FLOWS = {"browserFlow": "openit browser", "directGrantFlow": "openit direct grant"}
# A step of each of these flows that the changed file turns off, by the flow that holds it.
CHANGED_STEPS = {
    ADMIN_CONSOLE_FLOW: "openit admin console optional OTP",
    "openit browser forms": "openit browser optional OTP",
    "openit direct grant": "openit direct grant optional OTP",
}
PUBLIC_AUTH_URL = f"https://{AUTH_DOMAIN}"
MASTER_URL = f"{PUBLIC_AUTH_URL}:8443"
_TIMEOUT = 10.0
# What any update of a realm through the Admin API writes out as attributes: Keycloak
# 26.8.2's own defaults, which hold just the same while the attributes are absent.
_DEFAULTS_WRITTEN_OUT = {
    "clientOfflineSessionIdleTimeout": "0",
    "clientOfflineSessionMaxLifespan": "0",
    "clientSessionIdleTimeout": "0",
    "clientSessionMaxLifespan": "0",
    "oauth2DeviceCodeLifespan": "600",
    "oauth2DevicePollingInterval": "5",
    "scimApiEnabled": "false",
}
# Every brute-force setting of a realm representation in Keycloak 26.8.2.
_LOCKOUT_SETTINGS = (
    "bruteForceProtected",
    "permanentLockout",
    "maxTemporaryLockouts",
    "bruteForceStrategy",
    "failureFactor",
    "waitIncrementSeconds",
    "quickLoginCheckMilliSeconds",
    "minimumQuickLoginWaitSeconds",
    "maxFailureWaitSeconds",
    "maxDeltaTimeSeconds",
)


def _file_lockout() -> dict[str, Any]:
    """The lockout the openit realm's file sets, which master gets too (Q94)."""
    realm = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    lockout = {name: realm[name] for name in _LOCKOUT_SETTINGS if name in realm}
    assert lockout["bruteForceProtected"] is True
    assert lockout["permanentLockout"] is False
    # The settings the file has set since phase 5 (ASVS appendix B).
    assert set(lockout) >= set(_LOCKOUT_SETTINGS) - {"maxTemporaryLockouts"}
    return lockout


def _as_sets(client: dict[str, Any]) -> dict[str, Any]:
    """A client representation with its scope lists in a fixed order: Keycloak's varies."""
    scopes = ("defaultClientScopes", "optionalClientScopes")
    return client | {name: sorted(client[name]) for name in scopes}


def _master_state(admin: KeycloakAdmin) -> dict[str, Any]:
    """Everything of the master realm that an import could change, by a stable key."""

    def get(path: str) -> Any:
        response = admin.connection.raw_get(f"admin/realms/master{path}")
        assert response.status_code == 200, (path, response.text)
        return response.json()

    realm = get("")
    attributes = realm.pop("attributes")
    clients = {c["clientId"]: c for c in get("/clients")}
    return {
        "realm": realm,
        "attributes": attributes,
        "clients": clients,
        "roles": {r["name"]: r for r in get("/roles?briefRepresentation=false")},
        "client-scopes": {s["name"]: s for s in get("/client-scopes")},
        "flows": {f["alias"]: f for f in get("/authentication/flows")},
        "required-actions": {a["alias"]: a for a in get("/authentication/required-actions")},
        "components": {c["id"]: c for c in get("/components")},
        "groups": get("/groups"),
        "users": {u["username"] for u in get("/users")},
    }


@pytest.fixture(scope="module")
def installed() -> Iterator[tuple[BundleKeycloak, dict[str, Any]]]:
    """A Keycloak the bundle's files were applied to, and the master realm's state from
    just before its address was set."""
    with bundle_keycloak() as keycloak:
        apply_realm_file(keycloak.network, keycloak.values)
        before = _master_state(keycloak.admin("master"))
        keycloak.apply()
        yield keycloak, before


@pytest.fixture
def keycloak(installed: tuple[BundleKeycloak, dict[str, Any]]) -> BundleKeycloak:
    return installed[0]


def _client(admin: KeycloakAdmin, client_id: str) -> dict[str, Any]:
    uuid = admin.get_client_id(client_id)
    assert uuid is not None, client_id
    return admin.get_client(uuid)


def test_secrets_are_the_given_values_and_no_placeholder_is_left(
    keycloak: BundleKeycloak,
) -> None:
    """Ruling R7, plan review focus 2."""
    admin = keycloak.admin()
    for client_id, secret in (
        (WEB_CLIENT_ID, keycloak.values["OPENIT_WEB_CLIENT_SECRET"]),
        (BACKEND_CLIENT_ID, keycloak.values["OPENIT_BACKEND_CLIENT_SECRET"]),
    ):
        uuid = admin.get_client_id(client_id)
        assert uuid is not None
        assert admin.get_client_secrets(uuid)["value"] == secret
        assert "${" not in admin.get_client_secrets(uuid)["value"]
    web = _client(admin, WEB_CLIENT_ID)
    assert web["redirectUris"] == [f"{PUBLIC_BASE_URL}/auth/callback"]
    assert web["webOrigins"] == [PUBLIC_BASE_URL]

    # No client secret holds a placeholder, built-in clients' included.
    for client in admin.get_clients():
        assert "${" not in client.get("secret", ""), client["clientId"]

    # Keycloak's own message keys are not install values: they stay as written.
    offline = admin.get_realm_role("offline_access")
    assert offline["description"] == "${role_offline-access}"
    assert "OPENIT_" not in json.dumps(admin.get_clients())


def test_an_unset_install_value_stops_the_apply(keycloak: BundleKeycloak) -> None:
    """An unset value must not become the literal text `${...}`: the step refuses."""

    def without(name: str) -> dict[str, str]:
        return {k: v for k, v in keycloak.values.items() if k != name}

    uuid = keycloak.admin().get_client_id(WEB_CLIENT_ID)
    assert uuid is not None

    with pytest.raises(ApplyError, match="OPENIT_WEB_CLIENT_SECRET"):
        apply_realm_file(keycloak.network, without("OPENIT_WEB_CLIENT_SECRET"))
    with pytest.raises(ApplyError, match="OPENIT_AUTH_DOMAIN"):
        set_master_url(keycloak.network, without("OPENIT_AUTH_DOMAIN"))

    secret = keycloak.admin().get_client_secrets(uuid)["value"]
    assert secret == keycloak.values["OPENIT_WEB_CLIENT_SECRET"]


def test_the_realm_needs_no_keycloak_import(keycloak: BundleKeycloak) -> None:
    """The install has no human admin and no import at start: the service account is the
    one way in to the master realm."""
    admin = keycloak.admin("master")
    users = {u["username"] for u in admin.get_users()}
    assert users == set()
    assert {r["realm"] for r in admin.get_realms()} == {"master", REALM}


def test_the_master_realm_gets_its_address_content_policy_events_lockout_and_nothing_else(
    installed: tuple[BundleKeycloak, dict[str, Any]],
) -> None:
    keycloak, before = installed
    after = _master_state(keycloak.admin("master"))

    assert "frontendUrl" not in before["attributes"]
    assert after["attributes"] == before["attributes"] | _DEFAULTS_WRITTEN_OUT | {
        "frontendUrl": MASTER_URL
    }
    headers = before["realm"]["browserSecurityHeaders"]
    assert headers["contentSecurityPolicy"] != SCREEN_POLICY
    # Keycloak's own master realm stores no events and logs them (requirements §9).
    assert before["realm"]["eventsEnabled"] is False
    assert before["realm"]["eventsListeners"] == ["jboss-logging"]
    # Nor does it lock anyone out.
    assert before["realm"]["bruteForceProtected"] is False
    assert after["realm"] == before["realm"] | _file_lockout() | {
        "browserSecurityHeaders": headers | {"contentSecurityPolicy": SCREEN_POLICY},
        "eventsEnabled": True,
        "eventsExpiration": 180 * 24 * 60 * 60,
        "eventsListeners": [],
    }
    for part in before.keys() - {"attributes", "realm"}:
        assert after[part] == before[part], part

    # An update, which sets the address again, changes nothing at all.
    keycloak.apply()
    again = _master_state(keycloak.admin("master"))
    for part in after:
        assert again[part] == after[part], part


def _master_password_grant(keycloak: BundleKeycloak, username: str, password: str) -> None:
    """A password grant on master's admin-cli, which has it on as Keycloak makes it.
    Raises httpx.HTTPStatusError when Keycloak refuses."""
    keycloak.token(
        "master",
        {
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        },
    )


def test_a_master_user_is_locked_out_after_the_failures_the_file_allows(
    keycloak: BundleKeycloak,
) -> None:
    """Q94, phase 7 part 2 final review M3: master has no human user by default, but one
    made for a repair (`kc.sh bootstrap-admin user`) must not be open to guessing. A
    throwaway one, made and removed through the service account."""
    failures = _file_lockout()["failureFactor"]
    # Failures closer together than this lock at once, for another reason.
    spacing = _file_lockout()["quickLoginCheckMilliSeconds"] / 1000 + 0.5
    admin = keycloak.admin("master")
    username = f"repair-{uuid4().hex[:8]}"
    user_id = admin.create_user(
        {
            "username": username,
            "enabled": True,
            "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}],
        }
    )
    status = f"admin/realms/master/attack-detection/brute-force/users/{user_id}"

    def locked() -> bool:
        found = admin.connection.raw_get(status)
        assert found.status_code == 200, found.text
        return bool(found.json()["disabled"])

    try:
        _master_password_grant(keycloak, username, PASSWORD)
        for tried in range(1, failures + 1):
            time.sleep(spacing)
            with pytest.raises(httpx.HTTPStatusError):
                _master_password_grant(keycloak, username, "a wrong passphrase " + str(tried))
            assert locked() is (tried == failures), tried

        # Locked: the right password is refused too.
        with pytest.raises(httpx.HTTPStatusError):
            _master_password_grant(keycloak, username, PASSWORD)
    finally:
        admin.delete_user(user_id)
    assert username not in {u["username"] for u in admin.get_users()}


def test_an_update_puts_master_lockout_back(keycloak: BundleKeycloak) -> None:
    """The lockout is set on every install and update, as the file's values are on the
    openit realm, over what was changed by hand."""
    admin = keycloak.admin("master")
    admin.update_realm(
        "master", {"bruteForceProtected": False, "failureFactor": 30, "permanentLockout": True}
    )

    keycloak.apply()

    realm = keycloak.admin("master").get_realm("master")
    assert {name: realm[name] for name in _file_lockout()} == _file_lockout()


def _failed_password_login(keycloak: BundleKeycloak, realm: str, client_id: str) -> str:
    """A password grant for a user who does not exist; returns the username tried."""
    username = f"no-such-user-{uuid4().hex[:8]}"
    with pytest.raises(httpx.HTTPStatusError):
        keycloak.token(
            realm,
            {
                "grant_type": "password",
                "client_id": client_id,
                "username": username,
                "password": PASSWORD,
            },
        )
    return username


def test_a_failed_login_is_stored_as_an_event_and_never_logged(keycloak: BundleKeycloak) -> None:
    """Requirements §9 (logs carry no username or address): no realm has an event
    listener, so Keycloak's default `jboss-logging` writes no line for a failed login.
    The events are stored instead, on both realms, and an update takes away a listener
    that was added since. The openit realm's admin events do not need a listener either."""
    admin = keycloak.admin()
    # The openit realm has no client with the password grant on: one of the test's own.
    direct_id = f"failed-login-{uuid4().hex[:8]}"
    direct_uuid = admin.create_client(
        {"clientId": direct_id, "publicClient": True, "directAccessGrantsEnabled": True}
    )
    admin_events = admin.connection.raw_get(
        f"admin/realms/{REALM}/admin-events?operationTypes=CREATE&resourceTypes=CLIENT&max=1000"
    )
    assert admin_events.status_code == 200, admin_events.text
    assert f"clients/{direct_uuid}" in {e["resourcePath"] for e in admin_events.json()}
    # Master's admin-cli has the password grant on, as Keycloak makes it.
    realms = ((REALM, direct_id), ("master", "admin-cli"))

    def tried_and_checked() -> None:
        tried = {realm: _failed_password_login(keycloak, realm, client) for realm, client in realms}
        stdout, stderr = keycloak.container.get_logs()
        log = (stdout + stderr).decode(errors="replace")
        assert "[org.keycloak.events]" not in log
        for username in tried.values():
            assert username not in log
        for realm, username in tried.items():
            found = keycloak.admin(realm).connection.raw_get(
                f"admin/realms/{realm}/events?type=LOGIN_ERROR&max=1000"
            )
            assert found.status_code == 200, found.text
            stored = {e.get("details", {}).get("username") for e in found.json()}
            assert username in stored, realm

    tried_and_checked()
    for realm, _ in realms:
        assert keycloak.admin(realm).get_realm(realm)["eventsListeners"] == [], realm

    for realm, _ in realms:
        keycloak.admin(realm).update_realm(realm, {"eventsListeners": ["jboss-logging"]})
    keycloak.apply()

    for realm, _ in realms:
        assert keycloak.admin(realm).get_realm(realm)["eventsListeners"] == [], realm
    tried_and_checked()


def test_master_login_works_at_the_loopback_address(keycloak: BundleKeycloak) -> None:
    """The master console is reached at :8443 on the server; the openit realm stays on
    443. config-cli reaches the same Keycloak by its internal address."""
    token = keycloak.service_token()
    assert jwt_claims(token)["iss"] == f"{MASTER_URL}/realms/master"
    listed = httpx.get(
        f"{keycloak.url}/admin/realms/master",
        headers={"Authorization": f"Bearer {token}"},
        timeout=_TIMEOUT,
    )
    assert listed.status_code == 200, listed.text

    def through_proxy(path: str, host: str) -> httpx.Response:
        """What the proxy sends for a request to `host`."""
        return httpx.get(
            f"{keycloak.url}{path}",
            headers={"X-Forwarded-Host": host, "X-Forwarded-Proto": "https"},
            timeout=_TIMEOUT,
        )

    def console_addresses(realm: str, host: str) -> set[str]:
        """The scheme and host of every absolute address the admin console page names."""
        page = through_proxy(f"/admin/{realm}/console/", host)
        assert page.status_code == 200, page.text
        found = re.search(r'<script id="environment"[^>]*>(.*?)</script>', page.text, re.S)
        assert found, page.text[:500]
        environment = json.loads(found[1])
        return {
            re.sub(r"^(https?://[^/]+).*", r"\1", value)
            for value in environment.values()
            if isinstance(value, str) and value.startswith("http")
        }

    assert console_addresses("master", f"{AUTH_DOMAIN}:8443") == {MASTER_URL}
    assert console_addresses(REALM, AUTH_DOMAIN) == {PUBLIC_AUTH_URL}
    for realm, base in (("master", MASTER_URL), (REALM, PUBLIC_AUTH_URL)):
        discovery = through_proxy(f"/realms/{realm}/.well-known/openid-configuration", AUTH_DOMAIN)
        assert discovery.json()["issuer"] == f"{base}/realms/{realm}"


def test_the_service_client_still_logs_in_after_a_restart(keycloak: BundleKeycloak) -> None:
    """Every update restarts Keycloak and then runs config-cli again."""
    keycloak.restart()

    assert jwt_claims(keycloak.service_token())["azp"] == CONFIG_CLIENT_ID
    keycloak.apply()
    assert keycloak.admin("master").get_realm("master")["attributes"]["frontendUrl"] == MASTER_URL


def _changed_realm_file(directory: Path) -> Path:
    """The realm file with a realm value changed, and a step of the admin console's, the
    browser's and the direct grant's flow, which makes config-cli delete each of those
    flows and create it again."""
    realm = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    assert realm["ssoSessionIdleTimeout"] == 1800
    realm["ssoSessionIdleTimeout"] = 1500
    for holder, changed_step in CHANGED_STEPS.items():
        [flow] = [f for f in realm["authenticationFlows"] if f["alias"] == holder]
        [step] = [e for e in flow["authenticationExecutions"] if e.get("flowAlias") == changed_step]
        assert step["requirement"] == "CONDITIONAL"
        step["requirement"] = "DISABLED"
    changed = directory / REALM_FILE.name
    # Secrets are not in the file, only their placeholders.
    changed.write_text(json.dumps(realm), encoding="utf-8")
    changed.chmod(0o644)  # config-cli runs as a user of its own
    return changed


def test_applying_again_keeps_what_was_made_since(keycloak: BundleKeycloak, tmp_path: Path) -> None:
    """Plan review focus 3, design §7: accounts, sessions, key clients, what the operator
    made and the flow bindings (the console's, the browser's, the direct grant's) survive
    an update; the file's change applies."""
    admin = keycloak.admin()
    patient_name, admin_name = f"patient-{uuid4().hex[:8]}", f"admin-{uuid4().hex[:8]}"
    patient_id = admin.create_user(
        {
            "username": patient_name,
            "enabled": True,
            "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}],
        }
    )
    admin.assign_realm_roles(patient_id, [admin.get_realm_role(PATIENT_ROLE)])
    admin_id = admin.create_user(
        {
            "username": admin_name,
            "enabled": True,
            "credentials": [
                {"type": "password", "value": PASSWORD, "temporary": False},
                {
                    "type": "otp",
                    "secretData": json.dumps({"value": new_otp_secret()}),
                    "credentialData": json.dumps(
                        {"subType": "totp", "digits": 6, "period": 30, "algorithm": "HmacSHA1"}
                    ),
                },
            ],
        }
    )
    group = admin.get_group_by_path("/" + ADMIN_GROUP)
    admin.group_user_add(admin_id, group["id"])
    # An admin who has not set up OTP: a password alone must never give them a token.
    new_admin_name = f"new-admin-{uuid4().hex[:8]}"
    new_admin_id = admin.create_user(
        {
            "username": new_admin_name,
            "enabled": True,
            "credentials": [{"type": "password", "value": PASSWORD, "temporary": False}],
        }
    )
    admin.group_user_add(new_admin_id, group["id"])

    # A key client, the way the app makes one.
    key_id, key_secret = f"key-{uuid4()}", secrets.token_urlsafe(32)
    key_uuid = admin.create_client(
        {
            "clientId": key_id,
            "secret": key_secret,
            "enabled": True,
            "publicClient": False,
            "serviceAccountsEnabled": True,
            "standardFlowEnabled": False,
            "directAccessGrantsEnabled": False,
            "fullScopeAllowed": False,
        }
    )
    scope = next(s for s in admin.get_client_scopes() if s["name"] == AUDIENCE_SCOPE)
    admin.add_client_default_client_scope(key_uuid, scope["id"], {})
    key_client = admin.get_client(key_uuid)

    # A session: a refresh token from before the update.
    public_id = f"session-{uuid4().hex[:8]}"
    admin.create_client(
        {"clientId": public_id, "publicClient": True, "directAccessGrantsEnabled": True}
    )
    logged_in = keycloak.token(
        REALM,
        {
            "grant_type": "password",
            "client_id": public_id,
            "username": patient_name,
            "password": PASSWORD,
        },
    )

    admin.create_realm_role({"name": "operator-made"})
    admin.create_group({"name": "operator-made"})

    before_keys = admin.connection.raw_get(f"admin/realms/{REALM}/keys").json()["active"]
    before_backend = _as_sets(_client(admin, BACKEND_CLIENT_ID))["defaultClientScopes"]
    console = _client(admin, ADMIN_CONSOLE_CLIENT_ID)
    assert console["authenticationFlowBindingOverrides"] == {"browser": ADMIN_CONSOLE_FLOW_ID}

    keycloak.apply(_changed_realm_file(tmp_path))

    admin = keycloak.admin()
    # The changed values applied.
    assert admin.get_realm(REALM)["ssoSessionIdleTimeout"] == 1500

    def steps(flow_alias: str) -> list[dict[str, Any]]:
        """Every execution of a flow, its sub-flows' included."""
        found = admin.connection.raw_get(
            f"admin/realms/{REALM}/authentication/flows/{quote(flow_alias)}/executions"
        )
        assert found.status_code == 200, found.text
        listed: list[dict[str, Any]] = found.json()
        return listed

    for flow_alias in (ADMIN_CONSOLE_FLOW, *BOUND_FLOWS.values()):
        listed = steps(flow_alias)
        [step] = [e for e in listed if e["displayName"].endswith("optional OTP")]
        assert step["requirement"] == "DISABLED", flow_alias
        # Admin OTP stays required (Q83), and the conditions still have their settings.
        [admin_otp] = [e for e in listed if e["displayName"].endswith("admin OTP")]
        assert admin_otp["requirement"] == "CONDITIONAL", flow_alias
        conditions = [e for e in listed if e.get("providerId") == "conditional-user-role"]
        assert len(conditions) == 2, flow_alias
        assert all(e.get("authenticationConfig") for e in conditions), flow_alias

    # The realm is still bound to its own two flows, and so a password alone still gets a
    # new admin nothing.
    bound = admin.get_realm(REALM)
    assert {name: bound[name] for name in BOUND_FLOWS} == BOUND_FLOWS

    def password_grant(username: str) -> dict[str, str]:
        return {
            "grant_type": "password",
            "client_id": public_id,
            "username": username,
            "password": PASSWORD,
        }

    keycloak.token(REALM, password_grant(patient_name))
    with pytest.raises(httpx.HTTPStatusError):
        keycloak.token(REALM, password_grant(new_admin_name))

    # The flow was made again under the same id, and the console is still bound to it.
    flows = admin.connection.raw_get(f"admin/realms/{REALM}/authentication/flows").json()
    assert {f["id"] for f in flows if f["alias"] == ADMIN_CONSOLE_FLOW} == {ADMIN_CONSOLE_FLOW_ID}
    assert not any(f["alias"].startswith("TEMPORARY") for f in flows)
    console = _client(admin, ADMIN_CONSOLE_CLIENT_ID)
    assert console["authenticationFlowBindingOverrides"] == {"browser": ADMIN_CONSOLE_FLOW_ID}

    # Accounts and what they hold.
    assert admin.get_user_id(patient_name) == patient_id
    assert admin.get_user_id(admin_name) == admin_id
    assert PATIENT_ROLE in {r["name"] for r in admin.get_realm_roles_of_user(patient_id)}
    assert ADMIN_GROUP in {g["name"] for g in admin.get_user_groups(admin_id)}
    assert {c["type"] for c in admin.get_credentials(admin_id)} == {"password", "otp"}

    # The session, and the realm keys that sign it.
    assert admin.connection.raw_get(f"admin/realms/{REALM}/keys").json()["active"] == before_keys
    refreshed = keycloak.token(
        REALM,
        {
            "grant_type": "refresh_token",
            "client_id": public_id,
            "refresh_token": logged_in["refresh_token"],
        },
    )
    assert jwt_claims(refreshed["access_token"])["sub"] == patient_id

    # The key client still works, unchanged.
    assert _as_sets(admin.get_client(key_uuid)) == _as_sets(key_client)
    keycloak.token(REALM, {"grant_type": "client_credentials"}, auth=(key_id, key_secret))

    # What the operator made is not deleted.
    assert admin.get_realm_role("operator-made")
    assert admin.get_group_by_path("/operator-made")
    assert admin.get_client_id(public_id) is not None

    # An update leaves openit-backend's scopes as the first apply did.
    assert _as_sets(_client(admin, BACKEND_CLIENT_ID))["defaultClientScopes"] == before_backend
    assert before_backend == ["basic", "kc-admin-api", "roles", "service_account"]
    backend = keycloak.token(
        REALM,
        {"grant_type": "client_credentials"},
        auth=(BACKEND_CLIENT_ID, keycloak.values["OPENIT_BACKEND_CLIENT_SECRET"]),
    )
    claims = jwt_claims(backend["access_token"])
    assert "realm_access" not in claims and set(claims["resource_access"]) == {"realm-management"}


def test_applying_the_same_files_puts_the_files_values_back(keycloak: BundleKeycloak) -> None:
    """config-cli would skip files it has applied before; the settings turn that off, so
    every update returns the realm to the files."""
    keycloak.apply()
    admin = keycloak.admin()
    admin.update_realm(REALM, {"bruteForceProtected": False, "eventsExpiration": 60})

    keycloak.apply()

    realm = keycloak.admin().get_realm(REALM)
    assert realm["bruteForceProtected"] is True
    assert realm["eventsExpiration"] == 180 * 24 * 60 * 60


def test_the_screens_carry_the_policy_and_keycloaks_other_headers(
    installed: tuple[BundleKeycloak, dict[str, Any]],
) -> None:
    """ASVS 3.4.3, 3.4.6: the openit realm (config-cli) and the master realm (the one-shot
    after it) send the same policy, and both keep Keycloak's other headers. Only the policy
    differs from the headers Keycloak gave master by itself, before anything was set there,
    so a default that a Keycloak upgrade changes shows here. An update returns the policy to
    both; the openit realm's file names every header, so it returns each of that realm's."""
    keycloak, before = installed

    def realms_headers(realm: str) -> dict[str, str]:
        headers: dict[str, str] = keycloak.admin(realm).get_realm(realm)["browserSecurityHeaders"]
        return headers

    def change(realm: str, header: str, value: str) -> None:
        changed = realms_headers(realm) | {header: value}
        keycloak.admin(realm).update_realm(realm, {"browserSecurityHeaders": changed})
        assert realms_headers(realm) == changed

    default: dict[str, str] = before["realm"]["browserSecurityHeaders"]
    change(REALM, "xFrameOptions", "ALLOWALL")
    for realm in (REALM, "master"):
        change(realm, "contentSecurityPolicy", "frame-src 'none';")

    keycloak.apply()

    expected = default | {"contentSecurityPolicy": SCREEN_POLICY}
    for realm, host in ((REALM, AUTH_DOMAIN), ("master", f"{AUTH_DOMAIN}:8443")):
        assert realms_headers(realm) == expected, realm
        for path, status in (
            (f"/realms/{realm}/account/", 200),
            (f"/realms/{realm}/protocol/openid-connect/logout", 200),
            (f"/realms/{realm}/protocol/openid-connect/auth?client_id=no-such-client", 400),
            (f"/admin/{realm}/console/", 200),
        ):
            page = httpx.get(
                f"{keycloak.url}{path}",
                headers={"X-Forwarded-Host": host, "X-Forwarded-Proto": "https"},
                timeout=_TIMEOUT,
            )
            assert page.status_code == status, (path, page.text[:500])
            for name, header in (
                ("contentSecurityPolicy", "Content-Security-Policy"),
                ("xContentTypeOptions", "X-Content-Type-Options"),
                ("xFrameOptions", "X-Frame-Options"),
                ("referrerPolicy", "Referrer-Policy"),
                ("xRobotsTag", "X-Robots-Tag"),
                ("strictTransportSecurity", "Strict-Transport-Security"),
            ):
                assert page.headers.get_list(header) == [expected[name]], (path, header)
            assert "content-security-policy-report-only" not in page.headers, path


def test_the_realm_file_suits_the_admin_api() -> None:
    """The two things Keycloak 26.8.2's Admin API refuses (research note §4.3)."""
    realm = json.loads(REALM_FILE.read_text(encoding="utf-8"))
    aliases = [c["alias"] for c in realm["authenticatorConfig"]]
    assert len(aliases) == 6 and not any(":" in alias for alias in aliases)
    assert "realm-management" not in {c["clientId"] for c in realm["clients"]}
