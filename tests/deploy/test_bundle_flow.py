"""The whole install, used and then updated (phase 7 part 2 design §4, §7, §12; Q94).

One install, run from a copy of the repository so the update can change its files, and one
story in one browser engine, through the proxy under the real names, with the fake model
servers:

1. A patient registers; an openit admin approves them in the admin console on the login
   server's public name.
2. The patient starts a questionnaire, reads the reply as it streams in, sends one answer,
   sees the form change and issues an API key.
3. The master realm is refused on 443 and served on the server's own listener.
4. An app source file and an nginx file change, and the update command is run. Both
   changes show; the account, its login, its questionnaire and the API key still work, and
   the master realm is still refused on 443 and has its content policy again.

What single parts of the install do is pinned by the other files of tests/deploy/.
"""

import asyncio
import shutil
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final
from uuid import uuid4

import pytest
from playwright.async_api import Browser, BrowserContext, Page, async_playwright, expect

from tests.deploy.compose_support import (
    AUTH_DOMAIN,
    DOMAIN,
    LONG_RUNNING,
    ONE_SHOT,
    ROOT,
    Bundle,
    bundle,
)
from tests.deploy.fake_vllm import REPLY_PIECES
from tests.deploy.proxy_support import (
    ADMIN_CONSOLE,
    APP,
    AUTH,
    REALM_URL,
    Operator,
    Proxy,
    browsers_on,
    page_approve,
    page_open_user,
    page_register,
    page_sign_in,
)
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import (
    CONFIG_CLIENT_ID,
    PATIENT_ROLE,
    SCREEN_POLICY,
    new_otp_secret,
    totp,
)

pytestmark = pytest.mark.integration

_TIMEOUT_MS: Final = 30_000
_UPDATE_TIMEOUT_S: Final = 1500
_SETTLE_TIMEOUT_S: Final = 600
_REPLY: Final = "".join(REPLY_PIECES)
_COUNSELOR_SAYS: Final = f"상담원: {_REPLY}"
# What the changed app file and the changed nginx file answer with.
_MARK: Final = "openit-updated"
_NOT_APPROVED: Final = "관리자 승인 후 이용할 수 있습니다."
_MASTER_CONSOLE_PATH: Final = "/admin/master/console/"
_MASTER_TOKEN_PATH: Final = "/realms/master/protocol/openid-connect/token"

# Keeps every text a counselor bubble has had, to see a reply arrive in parts.
_RECORD_REPLIES: Final = """
() => {
  const seen = window.openitSeen = new Set();
  new MutationObserver(() => document.querySelectorAll(".bubble--counselor")
    .forEach((bubble) => seen.add(bubble.textContent)))
    .observe(document.body, {subtree: true, childList: true, characterData: true});
}
"""


# --- The install ------------------------------------------------------------------------------


def _copy_repository(destination: Path) -> Path:
    """The working tree's files, without what git ignores: what an operator has."""
    listed = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    for name in filter(None, listed.stdout.split("\0")):
        source = ROOT / name
        if not source.is_file():  # Deleted, not committed yet.
            continue
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)  # With its mode: mounted files must stay readable.
    return destination


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    repository = _copy_repository(tmp_path_factory.mktemp("repository"))
    with bundle(tmp_path_factory.mktemp("flow"), root=repository) as install:
        install.up()
        yield install


@contextmanager
def _operator(install: Bundle, proxy: Proxy) -> Iterator[Operator]:
    with proxy.client() as client:
        yield Operator(client, install.values["OPENIT_KEYCLOAK_CONFIG_SECRET"])


# --- The browser ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Key:
    client_id: str
    secret: str


async def _context(browser: Browser, **options: Any) -> BrowserContext:
    context = await browser.new_context(
        ignore_https_errors=True, viewport={"width": 1280, "height": 900}, **options
    )
    context.set_default_timeout(_TIMEOUT_MS)
    return context


async def _log_in(page: Page, username: str) -> None:
    await page.get_by_role("link", name="로그인").click()
    await page_sign_in(page, username)


async def _register(page: Page, username: str) -> None:
    """A new account, which the app lets in nowhere yet."""
    await page.goto(f"{APP}/")
    await page.get_by_role("link", name="로그인").click()
    await page.locator("#kc-registration a").click()
    await page_register(page, username)
    await expect(page.get_by_text(_NOT_APPROVED)).to_be_visible()
    await page.get_by_role("button", name="로그아웃").click()
    await expect(page.get_by_role("link", name="로그인")).to_be_visible()


async def _approve(page: Page, operator: Operator, username: str) -> None:
    """An openit admin, with password and code, approves `username` in the console on the
    public name."""
    admin, otp_secret = f"admin-{uuid4().hex[:12]}", new_otp_secret()
    operator.make_user(admin, admin=True, otp_secret=otp_secret)
    [found] = operator.get(f"openit/users?username={username}&exact=true")

    await page.goto(ADMIN_CONSOLE)
    await page_sign_in(page, admin)
    await page.fill("#otp", totp(otp_secret))
    await page.click("#kc-login")
    await expect(page.get_by_test_id("nav-item-users")).to_be_visible()
    assert page.url.startswith(f"{AUTH}/admin/openit/console/"), page.url
    await page_open_user(page, username)
    await page_approve(page, found["id"])

    roles = operator.get(f"openit/users/{found['id']}/role-mappings/realm")
    assert PATIENT_ROLE in {role["name"] for role in roles}


async def _send(page: Page, words: str, bubbles: int) -> None:
    """Send `words` and wait for the counselor's whole reply, the `bubbles`th bubble."""
    box = page.get_by_role("textbox", name="보낼 말")
    await box.fill(words)
    await box.press("Enter")
    await expect(page.locator(".bubble")).to_have_count(bubbles)
    await expect(page.locator(".bubble--counselor").last).to_have_text(_COUNSELOR_SAYS)


async def _first_questionnaire(page: Page, username: str) -> None:
    """The counselor speaks first, in parts; one answer shows on the form."""
    await _log_in(page, username)
    await expect(page.get_by_text("아직 문진이 없습니다.")).to_be_visible()
    await page.evaluate(_RECORD_REPLIES)
    async with page.expect_response(lambda r: r.url.endswith("/turns")) as turn:
        await page.get_by_role("button", name="새 문진 시작").click()
    assert (await turn.value).headers["content-type"].startswith("text/event-stream")
    await expect(page.locator(".bubble--counselor")).to_have_text(_COUNSELOR_SAYS)
    seen: list[str] = await page.evaluate("[...window.openitSeen]")
    partial = [t for t in seen if t != _COUNSELOR_SAYS and _COUNSELOR_SAYS.startswith(t)]
    assert partial, seen  # The reply grew on the screen: nothing held it back.

    selected = page.locator('.paper [data-selected="true"]')
    await expect(page.locator(".paper")).to_be_visible()
    await expect(selected).to_have_count(0)
    await _send(page, "아니요, 진단받은 적 없습니다.", 3)
    await expect(selected).to_have_count(2)  # The first item's two fields.


async def _issue_key(page: Page) -> Key:
    await page.get_by_role("link", name="API 키").click()
    await expect(page.get_by_text("발급한 키가 없습니다.")).to_be_visible()
    await page.get_by_role("textbox", name="키 이름").fill("home monitor")
    await page.get_by_role("button", name="키 발급").click()
    shown = page.get_by_role("region", name="새 키의 비밀값")
    await expect(shown).to_be_visible()
    client_id = (await shown.locator(".key-id").inner_text()).strip()
    secret = (await shown.locator(".secret-value").inner_text()).strip()
    assert client_id.startswith("key-") and len(secret) >= 32
    return Key(client_id, secret)


async def _first_visit(endpoint: str, operator: Operator) -> tuple[str, Key, Any]:
    """Registration, approval, a questionnaire and a key. The patient's name, the key and
    the browser's cookies as they are at the end."""
    username = f"patient-{uuid4().hex[:12]}"
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect(endpoint)
        try:
            patient_context = await _context(browser)
            patient = await patient_context.new_page()
            await _register(patient, username)
            await _approve(await (await _context(browser)).new_page(), operator, username)
            await _first_questionnaire(patient, username)
            key = await _issue_key(patient)
            return username, key, await patient_context.storage_state()
        finally:
            await browser.close()


async def _go_on(page: Page) -> None:
    """From the list, open the questionnaire as it was left and answer one more question."""
    await page.get_by_role("link", name="이어 하기").click()
    selected = page.locator('.paper [data-selected="true"]')
    await expect(page.locator(".bubble")).to_have_count(3)
    await expect(selected).to_have_count(2)
    await _send(page, "그것도 아닙니다.", 5)
    await expect(selected).to_have_count(4)


async def _later_visit(endpoint: str, username: str, cookies: Any) -> None:
    """After the update: the login from before it, then a new one."""
    async with async_playwright() as playwright:
        browser = await playwright.chromium.connect(endpoint)
        try:
            kept = await (await _context(browser, storage_state=cookies)).new_page()
            await kept.goto(f"{APP}/")
            await expect(kept.get_by_role("link", name="이어 하기")).to_be_visible()

            fresh = await (await _context(browser)).new_page()
            await fresh.goto(f"{APP}/")
            await _log_in(fresh, username)
            await _go_on(fresh)
        finally:
            await browser.close()


# --- The API key ------------------------------------------------------------------------------


def _patients_data(proxy: Proxy, key: Key) -> dict[str, Any]:
    """The patient's one questionnaire as a program with the key reads it: a token from the
    login server's public name, then the API."""
    with proxy.client() as client:
        token = client.post(
            f"{REALM_URL}/protocol/openid-connect/token",
            data={"grant_type": "client_credentials"},
            auth=(key.client_id, key.secret),
        )
        assert token.status_code == 200, token.text
        bearer = {"Authorization": f"Bearer {token.json()['access_token']}"}

        def read(path: str) -> Any:
            response = client.get(f"{APP}/api/v1/{path}", headers=bearer)
            assert response.status_code == 200, (path, response.text)
            return response.json()

        [session] = read("sessions")
        one = f"sessions/{session['id']}"
        return {
            "session": session,
            "messages": read(f"{one}/messages"),
            "questionnaire": read(f"{one}/questionnaire"),
        }


# --- The master realm -------------------------------------------------------------------------


def _master_policy(proxy: Proxy) -> list[str]:
    answer = proxy.raw("GET", AUTH_DOMAIN, _MASTER_CONSOLE_PATH, port=8443)
    assert answer.status == 200 and not answer.from_proxy, answer.body[:300]
    return answer.all("Content-Security-Policy")


def _assert_master_is_for_the_server_alone(proxy: Proxy, operator: Operator) -> None:
    """Q94: on 443 even the right secret gets nothing; on 8443 the install's service
    account logs in and reads the realm."""
    assert proxy.raw("GET", AUTH_DOMAIN, _MASTER_CONSOLE_PATH).status == 404
    with proxy.client() as client:
        refused = client.post(
            f"{AUTH}{_MASTER_TOKEN_PATH}",
            data={"grant_type": "client_credentials"},
            auth=(CONFIG_CLIENT_ID, operator.secret),
        )
    assert refused.status_code == 404 and "<center>nginx</center>" in refused.text

    assert operator.get("master")["realm"] == "master"
    assert _master_policy(proxy) == [SCREEN_POLICY]


# --- The update -------------------------------------------------------------------------------


def _replace(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def _change_sources(repository: Path) -> None:
    """One app source file and one nginx file, in the install's copy of the repository."""
    assert repository != ROOT
    _replace(
        repository / "src" / "openit" / "interfaces" / "api" / "health.py",
        'return {"status": "ok"}',
        f'return {{"status": "ok", "release": "{_MARK}"}}',
    )
    closed = "    location = /readyz { return 404; }\n"
    _replace(
        repository / "deploy" / "nginx" / "templates" / "default.conf.template",
        closed,
        f'{closed}    location = /openit-release {{ return 200 "{_MARK}"; }}\n',
    )


def _shown_changes(proxy: Proxy) -> tuple[bool, bool]:
    """Whether the app's change and the proxy's change are what answers."""
    app = proxy.raw("GET", DOMAIN, "/healthz")
    assert app.status == 200, app.body
    nginx = proxy.raw("GET", DOMAIN, "/openit-release")
    return _MARK.encode() in app.body, nginx.body == _MARK.encode()


def _settled(containers: dict[str, dict[str, Any]]) -> bool:
    running = all(containers[n]["State"]["Health"]["Status"] == "healthy" for n in LONG_RUNNING)
    done = all(
        (containers[n]["State"]["Status"], containers[n]["State"]["ExitCode"]) == ("exited", 0)
        for n in ONE_SHOT
    )
    return running and done


def _update(install: Bundle) -> None:
    """The update command (design §4), then wait for what it started."""
    before = install.containers()

    install.compose("up", "-d", "--build", "--force-recreate", timeout=_UPDATE_TIMEOUT_S)

    deadline = time.monotonic() + _SETTLE_TIMEOUT_S
    while not _settled(after := install.containers()):
        assert time.monotonic() < deadline, install.logs()
        time.sleep(2.0)
    assert set(after) == set(before) == {*LONG_RUNNING, *ONE_SHOT}
    for name in after:
        assert after[name]["Id"] != before[name]["Id"], name


# --- The story --------------------------------------------------------------------------------


def test_the_bundle_serves_a_patient_and_keeps_them_through_an_update(running: Bundle) -> None:
    proxy = Proxy(running)
    with _operator(running, proxy) as operator:
        with browsers_on(running) as endpoint:
            username, key, cookies = asyncio.run(_first_visit(endpoint, operator))
        _assert_master_is_for_the_server_alone(proxy, operator)
        # A change by hand in the master console, which the update is to undo.
        headers = operator.get("master")["browserSecurityHeaders"]
        weaker = headers | {"contentSecurityPolicy": "frame-src 'self';"}
        operator.request("PUT", "master", json={"browserSecurityHeaders": weaker})
        assert _master_policy(proxy) == ["frame-src 'self';"]
    before = _patients_data(proxy, key)
    assert len(before["messages"]) == 2, before["messages"]

    _change_sources(running.root)
    assert _shown_changes(proxy) == (False, False)  # Changed files alone change nothing.
    _update(running)

    proxy = Proxy(running)  # New containers, new published ports.
    assert _shown_changes(proxy) == (True, True)
    with _operator(running, proxy) as operator:
        _assert_master_is_for_the_server_alone(proxy, operator)
    assert _patients_data(proxy, key) == before
    with browsers_on(running) as endpoint:
        asyncio.run(_later_visit(endpoint, username, cookies))
    after = _patients_data(proxy, key)
    assert len(after["messages"]) == 3, after["messages"]
    assert after["session"]["id"] == before["session"]["id"]
