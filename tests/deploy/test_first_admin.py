"""The first openit admin, made by one operator command (Q59, Q83, Q87 item 16; phase 7
part 3 design "첫 관리자", plan review focus 4 and 5).

One install. The operator runs, right after the first `up`,

    docker compose run --rm --no-deps keycloak-master /opt/openit/first-admin.sh <username>

which makes a new account in `openit-admins` with a temporary password printed once, on
its own standard output only. Each test first empties `openit-admins` (deleting the
accounts in it, which are the tests' own) and so runs alone as well as in any order.
"""

import asyncio
import re
import subprocess
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Final
from uuid import uuid4

import pytest
from playwright.async_api import async_playwright, expect

from tests.deploy.compose_support import Bundle, bundle
from tests.deploy.proxy_support import (
    ADMIN_CONSOLE,
    AUTH,
    Operator,
    Proxy,
    browsers_on,
    page_approve,
    page_open_user,
    page_sign_in,
)
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import ADMIN_GROUP, PATIENT_ROLE, REALM, totp

pytestmark = pytest.mark.integration

SCRIPT: Final = "/opt/openit/first-admin.sh"
# The exit codes the script documents.
MADE, FAILED, USAGE, ADMIN_EXISTS, NAME_TAKEN = 0, 1, 2, 3, 4
# The realm's passwordPolicy asks for 15 at least.
_SHORTEST_PASSWORD: Final = 20
_BROWSER_TIMEOUT_MS: Final = 30_000


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    with bundle(tmp_path_factory.mktemp("first-admin")) as install:
        install.up()
        yield install


@pytest.fixture(scope="module")
def proxy(running: Bundle) -> Proxy:
    return Proxy(running)


@pytest.fixture
def operator(running: Bundle, proxy: Proxy) -> Iterator[Operator]:
    with proxy.client() as client:
        yield Operator(client, running.values["OPENIT_KEYCLOAK_CONFIG_SECRET"])


def _first_admin(install: Bundle, *args: str) -> subprocess.CompletedProcess[str]:
    """The operator's command, as documented."""
    return install.compose(
        "run", "--rm", "--no-deps", "keycloak-master", SCRIPT, *args, check=False
    )


def _group_id(operator: Operator) -> str:
    group_id: str = operator.get(f"{REALM}/group-by-path/{ADMIN_GROUP}")["id"]
    return group_id


def _admins(operator: Operator) -> list[str]:
    """The usernames in openit-admins, enabled or not."""
    members = operator.get(f"{REALM}/groups/{_group_id(operator)}/members")
    return sorted(u["username"] for u in members)


def _empty_admins(operator: Operator) -> None:
    """openit-admins as an install leaves it: no member and no subgroup."""
    group_id = _group_id(operator)
    for user in operator.get(f"{REALM}/groups/{group_id}/members"):
        operator.request("DELETE", f"{REALM}/users/{user['id']}")
    for child in operator.get(f"{REALM}/groups/{group_id}/children"):
        operator.request("DELETE", f"{REALM}/groups/{child['id']}")
    assert _admins(operator) == []


@pytest.fixture
def no_admins(operator: Operator) -> None:
    _empty_admins(operator)


def _config_runs(install: Bundle) -> tuple[str, str, str]:
    """When keycloak-config, which applies the realm file, last started and ended."""
    found = install.containers()["keycloak-config"]
    return found["Id"], found["State"]["StartedAt"], found["State"]["FinishedAt"]


def _user(operator: Operator, username: str) -> dict[str, Any] | None:
    found = operator.get(f"{REALM}/users?username={username}&exact=true")
    return found[0] if found else None


@dataclass(frozen=True)
class Made:
    """One successful run of the command."""

    username: str
    password: str
    run: subprocess.CompletedProcess[str]


@pytest.fixture
def made(running: Bundle, no_admins: None) -> Made:
    username = _name("first-admin")
    run = _first_admin(running, username)
    assert run.returncode == MADE, (run.stdout, run.stderr)
    found = re.findall(r"^temporary password: (\S+)$", run.stdout, re.MULTILINE)
    assert len(found) == 1, run.stdout
    return Made(username, found[0], run)


# --- Refused before anything is made ---------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("two", "names"),
        ("Upper-Case",),
        ("ab",),
        ('quote"d',),
        ("name@example.test",),
        ("josé",),
        ("line\nbreak",),
    ],
    ids=["none", "two", "upper", "short", "quote", "email", "accent", "newline"],
)
def test_a_missing_or_bad_username_is_refused(
    running: Bundle, operator: Operator, no_admins: None, args: tuple[str, ...]
) -> None:
    run = _first_admin(running, *args)

    assert run.returncode == USAGE, (run.stdout, run.stderr)
    assert "usage" in run.stderr.lower(), run.stderr
    assert run.stdout == ""
    assert _admins(operator) == []


def test_a_username_that_is_taken_is_refused(
    running: Bundle, operator: Operator, no_admins: None
) -> None:
    """Q87 item 16: an admin is a new account. A patient is never made one this way."""
    patient = _name("patient")
    patient_id = operator.patient(patient)

    run = _first_admin(running, patient)

    assert run.returncode == NAME_TAKEN, (run.stdout, run.stderr)
    assert patient in run.stderr
    assert run.stdout == ""
    assert _admins(operator) == []
    assert operator.get(f"{REALM}/users/{patient_id}").get("requiredActions") == []


def test_a_subgroup_of_the_admins_group_is_refused(
    running: Bundle, operator: Operator, no_admins: None
) -> None:
    """A subgroup's members hold openit-admins' roles too."""
    group_id = _group_id(operator)
    operator.request("POST", f"{REALM}/groups/{group_id}/children", json={"name": _name("sub")})
    username = _name("first-admin")
    try:
        run = _first_admin(running, username)

        assert run.returncode == ADMIN_EXISTS, (run.stdout, run.stderr)
        assert "subgroup" in run.stderr, run.stderr
        assert run.stdout == ""
        assert _user(operator, username) is None
    finally:
        _empty_admins(operator)


def test_no_run_applies_the_realm_again(
    running: Bundle, operator: Operator, no_admins: None
) -> None:
    """A run, made or refused, must not start keycloak-config: applying the realm file
    would take back what an admin changed by hand since the last update."""
    before = _config_runs(running)
    original = operator.get(REALM)["displayName"]
    by_hand = f"changed by hand {uuid4().hex[:8]}"
    operator.request("PUT", REALM, json={"displayName": by_hand})
    patient = _name("patient")
    operator.patient(patient)
    try:
        runs = [_first_admin(running, name) for name in (patient, _name("first"), _name("next"))]

        codes = [run.returncode for run in runs]
        assert codes == [NAME_TAKEN, MADE, ADMIN_EXISTS], [run.stderr for run in runs]
        assert "keycloak-config" not in "".join(run.stderr for run in runs)
        assert _config_runs(running) == before
        assert operator.get(REALM)["displayName"] == by_hand
    finally:
        operator.request("PUT", REALM, json={"displayName": original})


# --- The first admin ------------------------------------------------------------------------


def test_the_command_makes_a_new_admin_who_must_set_a_password_and_otp(
    made: Made, operator: Operator
) -> None:
    assert made.run.stdout.count(made.password) == 1
    assert re.search(rf"^username: {re.escape(made.username)}$", made.run.stdout, re.MULTILINE)
    assert made.password not in made.run.stderr
    assert len(made.password) >= _SHORTEST_PASSWORD
    assert made.password != made.username

    assert _admins(operator) == [made.username]
    user = _user(operator, made.username)
    assert user is not None and user["enabled"] is True
    assert sorted(user["requiredActions"]) == ["CONFIGURE_TOTP", "UPDATE_PASSWORD"]
    # Keycloak keeps "temporary" as the required action UPDATE_PASSWORD, not on the password.
    credentials = operator.get(f"{REALM}/users/{user['id']}/credentials")
    assert [c["type"] for c in credentials] == ["password"]


def test_the_password_is_left_in_no_log_and_no_container(made: Made, running: Bundle) -> None:
    """Review focus 4: `run --rm` removed the container and its log; the password was
    made inside it, so it was in no command line or environment of a container left."""
    logs = running.compose("logs", "--no-color", "--timestamps").stdout
    assert made.password not in logs

    label = f"label=com.docker.compose.project={running.project}"
    listed = subprocess.run(
        ["docker", "ps", "--all", "--no-trunc", "--filter", label, "--format", "{{json .}}"],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout
    assert listed.strip(), "the install's containers are listed"
    assert made.password not in listed
    assert "keycloak-master-run" not in listed  # The command's own container is gone.

    ids = subprocess.run(
        ["docker", "ps", "--all", "--quiet", "--filter", label],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    ).stdout.split()
    inspected = subprocess.run(
        ["docker", "inspect", *ids], capture_output=True, text=True, timeout=60, check=True
    ).stdout
    assert made.password not in inspected


def test_the_first_login_sets_a_password_and_otp_and_the_console_works(
    made: Made, running: Bundle, operator: Operator
) -> None:
    """Q83: the admin console demands both before it opens; then the admin approves a
    patient there."""
    pending = _name("pending")
    pending_id = operator.make_user(pending)
    new_password = f"first admin's own {uuid4().hex[:8]}"

    async def first_login(endpoint: str) -> set[str]:
        async with async_playwright() as playwright:
            browser = await playwright.chromium.connect(endpoint)
            try:
                context = await browser.new_context(
                    ignore_https_errors=True, viewport={"width": 1400, "height": 1000}
                )
                context.set_default_timeout(_BROWSER_TIMEOUT_MS)
                page = await context.new_page()
                await page.goto(ADMIN_CONSOLE)
                await page_sign_in(page, made.username, made.password)
                asked: set[str] = set()
                for _ in range(2):  # Keycloak decides the order.
                    update = page.locator("#password-new")
                    otp = page.locator("#kc-totp-settings-form")
                    await expect(update.or_(otp)).to_be_visible()
                    if await update.count():
                        for selector in ("#password-new", "#password-confirm"):
                            await page.fill(selector, new_password)
                        await page.click("#kc-submit")
                        await expect(update).to_have_count(0)
                        asked.add("password")
                    else:
                        await page.click("#mode-manual")
                        key = page.locator("#kc-totp-secret-key")
                        secret = "".join((await key.inner_text()).split())
                        await page.fill("#totp", totp(secret))
                        await page.fill("#userLabel", "operator's phone")
                        await page.click("#saveTOTPBtn")
                        await expect(otp).to_have_count(0)
                        asked.add("otp")
                await expect(page.get_by_test_id("nav-item-users")).to_be_visible()
                assert page.url.startswith(f"{AUTH}/admin/{REALM}/console/"), page.url
                await page_open_user(page, pending)
                await page_approve(page, pending_id)
                return asked
            finally:
                await browser.close()

    with browsers_on(running) as endpoint:
        asked = asyncio.run(first_login(endpoint))

    assert asked == {"password", "otp"}
    user = _user(operator, made.username)
    assert user is not None and user["requiredActions"] == []
    credentials = operator.get(f"{REALM}/users/{user['id']}/credentials")
    # The temporary one is kept for the realm's passwordHistory.
    assert sorted(c["type"] for c in credentials) == ["otp", "password", "password-history"]
    roles = operator.get(f"{REALM}/users/{pending_id}/role-mappings/realm")
    assert PATIENT_ROLE in {role["name"] for role in roles}


# --- A second run ---------------------------------------------------------------------------


def test_a_second_run_is_refused_also_when_the_admin_is_disabled(
    made: Made, running: Bundle, operator: Operator
) -> None:
    """Review focus 5: the next admins are made in the console, by an admin."""
    for state in ("enabled", "disabled"):
        if state == "disabled":
            user = _user(operator, made.username)
            assert user is not None
            operator.request("PUT", f"{REALM}/users/{user['id']}", json={"enabled": False})
        another = _name("second-admin")

        run = _first_admin(running, another)

        assert run.returncode == ADMIN_EXISTS, (state, run.stdout, run.stderr)
        assert ADMIN_GROUP in run.stderr, run.stderr
        assert run.stdout == ""
        assert _user(operator, another) is None, state
        assert _admins(operator) == [made.username], state
