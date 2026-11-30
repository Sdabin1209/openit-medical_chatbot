"""The built web app in real browsers (phase 6 design §7).

The app from `create_app` serves `web/dist` over https, against a real Keycloak with the
deploy realm, a PostgreSQL container and two fake OpenAI-compatible servers standing in
for vLLM A and B. One patient's whole visit runs in Chromium, Firefox and WebKit, on a
phone-sized Chromium and at 320 px; a second test does it with the keyboard alone.

Every app screen and every Keycloak screen the patient meets is checked with axe
(WCAG 2.x A and AA; Firefox only in part, see `_axe`), for content wider than the window,
and for anything the Content Security Policy refused. Keycloak's own pages are plain http
on a mapped port: all three engines keep its Secure cookies on localhost, so it needs no
https of its own here.

With `OPENIT_SCREENSHOT_DIR` set, the Chromium runs (desktop, phone and 320 px) save
full-page screenshots there for a person to look at: the welcome page, Keycloak's login (also
with a wrong password) and registration in the openit theme, the start screen, the conversation
(and on a narrow screen each tab), a failed turn, the list, a delete question, the result
page, the API keys and a revisit confirmation. Nothing compares them. Only Chromium takes
them: WebKit's screenshot adds a style element, which the page's policy refuses, and that
report could not be told from one of the app's own.
"""

import asyncio
import os
import re
import secrets
import shutil
import subprocess
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

import httpx
import pytest
from axe_playwright_python.async_playwright import Axe  # type: ignore[import-untyped]
from playwright.async_api import (
    Browser,
    BrowserContext,
    ConsoleMessage,
    Locator,
    Page,
    Playwright,
    async_playwright,
    expect,
)
from pydantic import SecretStr

from openit.adapters.db.migrate import upgrade_to_head
from openit.interfaces.api.app import create_app
from openit.interfaces.settings import AppSettings
from tests.domain.turn.fakes import NATIONAL_DIR
from tests.domain.turn.scripts import answered, next_turn
from tests.e2e.test_model_free_flow import BROKEN_JSON, FIRST_ANSWER, NATIONAL, PROMPTS_DIR
from tests.support.browser import BROWSERS, connect, free_port, served
from tests.support.docker_probe import docker_unreachable
from tests.support.fake_openai import FakeOpenAIServer, FakeReply
from tests.support.keycloak import PATIENT_ROLE, KeycloakRealm, running_keycloak

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "web"
SCREENSHOT_ENV: Final = "OPENIT_SCREENSHOT_DIR"

WCAG_TAGS: Final = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
# Found in Keycloak's own pages, which the app does not draw (docs/accessibility-checklist.md).
KNOWN_KEYCLOAK_FINDINGS: Final = frozenset(
    {
        # The account console's language picker: its accessible name leaves out the shown words.
        ("keycloak-account", "label-content-name-mismatch"),
        # The account console's row menu button on a phone has no name.
        ("keycloak-account", "button-name"),
    }
)
CSP_MARK: Final = "openit-csp-violation"
_REPORT_CSP: Final = f"""
document.addEventListener("securitypolicyviolation", (e) => console.warn(
  "{CSP_MARK} " + e.violatedDirective + " " + e.blockedURI + " "
  + (e.sourceFile || "") + ":" + e.lineNumber), true);
"""
# What a browser itself writes to the console when the policy refuses something.
_CSP_WORDS: Final = re.compile(r"content[- ]security[- ]policy", re.IGNORECASE)

# The screens before the first conversation, and the checks' own control screens.
FIREFOX_FULL_SCREENS: Final = frozenset(
    {
        "login",
        "keycloak-login",
        "keycloak-login-wrong",
        "keycloak-register",
        "not-approved",
        "sessions-empty",
        "clean",
        "broken",
    }
)

KOREAN_HALF_DAY: Final = re.compile("오전|오후")
TIMEOUT_MS: Final = 15_000

# The first reply comes in two parts, far enough apart to see the first alone.
GREETING: Final = ("안녕하세요. ", "첫 문항을 묻겠습니다.")
SECOND_REPLY: Final = "알겠습니다. 다음 문항입니다."
THIRD_REPLY: Final = "네, 적어 두었습니다."
ANSWER: Final = "아니요, 진단받은 적 없습니다."
MORE: Final = "고혈압은 있습니다."
LOST: Final = "이 말은 저장되지 않습니다."
FAILED_TURN: Final = "답을 만들지 못했습니다. 다시 보내 주세요."


@pytest.fixture(scope="module")
def web_dist() -> Path:
    """The web app, built as it would be deployed."""
    npm = shutil.which("npm")
    if npm is None or not (WEB / "node_modules").is_dir():
        pytest.skip("npm and web/node_modules are needed to build the web app")
    subprocess.run([npm, "--prefix", str(WEB), "run", "build"], check=True, capture_output=True)
    return WEB / "dist"


@dataclass(frozen=True)
class Site:
    """Where the app will be served, and the Keycloak that sends browsers back there."""

    port: int
    keycloak: KeycloakRealm

    @property
    def base_url(self) -> str:
        return f"https://localhost:{self.port}"


@pytest.fixture(scope="module")
def site() -> Iterator[Site]:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    # The realm takes the app's address at its start, so the port is chosen first.
    port = free_port()
    with running_keycloak(f"https://localhost:{port}") as realm:
        yield Site(port, realm)


@dataclass(frozen=True)
class Models:
    a: FakeOpenAIServer
    b: FakeOpenAIServer


@contextmanager
def _running_app(site: Site, database_url: str, web_dir: Path, models: Models) -> Iterator[str]:
    keycloak = site.keycloak
    settings = AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=SecretStr(database_url),
        questionnaire_dir=NATIONAL_DIR,
        prompts_dir=PROMPTS_DIR,
        vllm_a_url=models.a.base_url,
        vllm_b_url=models.b.base_url,
        keycloak_public_url=keycloak.url,
        keycloak_internal_url=keycloak.url,
        web_client_secret=SecretStr(keycloak.web_client_secret),
        backend_client_secret=SecretStr(keycloak.backend_client_secret),
        public_base_url=site.base_url,
        session_secret=SecretStr(secrets.token_urlsafe(32)),
        address_limits="on",
        web_dir=web_dir,
    )
    with served(create_app(settings), port=site.port) as base:
        yield base


async def _axe(page: Page, screen: str) -> list[dict[str, Any]]:
    """The violations on the screen: every WCAG rule, except in Firefox after the first
    conversation starts.

    Playwright's Firefox segfaults (libxul, the same instruction each time) under a full
    axe run on the conversation screen or in a process that has had one; the same visit
    without axe never did. There only the contrast rule runs, the one whose answer depends
    on the engine's own styles. Chromium and WebKit run every rule on every screen."""
    browser = page.context.browser
    firefox = browser is not None and browser.browser_type.name == "firefox"
    only: dict[str, Any] = {"type": "tag", "values": WCAG_TAGS}
    if firefox and screen not in FIREFOX_FULL_SCREENS:
        only = {"type": "rule", "values": ["color-contrast"]}
    results = await Axe().run(page, options={"runOnly": only})
    return list(results.response["violations"])


@dataclass
class Watch:
    """One browser page, and everything found wrong on the screens it showed."""

    page: Page
    base_url: str
    shots: Path | None = None
    refused: list[str] = field(default_factory=list)
    found: list[str] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)

    @classmethod
    async def on(cls, context: BrowserContext, base_url: str, shots: Path | None = None) -> "Watch":
        context.set_default_timeout(TIMEOUT_MS)
        await context.add_init_script(_REPORT_CSP)
        page = await context.new_page()
        watch = cls(page, base_url, shots)

        def note(message: ConsoleMessage) -> None:
            if message.text.startswith(CSP_MARK) or _CSP_WORDS.search(message.text):
                watch.refused.append(f"{page.url.split('?')[0]}: {message.text}")

        page.on("console", note)
        page.on("pageerror", lambda error: watch.found.append(f"{page.url}: {error}"))
        return watch

    async def screen(self, name: str) -> None:
        """Check the screen as it stands. Wait for its content before calling this."""
        page = self.page
        violations = await _axe(page, name)
        for violation in violations:
            if (name, violation["id"]) in KNOWN_KEYCLOAK_FINDINGS:
                continue
            targets = "; ".join(str(node["target"]) for node in violation["nodes"][:4])
            self.found.append(f"{name}: axe {violation['id']} ({violation['impact']}) {targets}")
        wider = await page.evaluate(
            "() => document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        if wider > 0:
            self.found.append(f"{name}: the page is {wider} px wider than the window")
        if page.url.startswith(self.base_url):
            # Each app screen names the tab after itself (WCAG 2.4.2).
            title = await page.title()
            if not title.endswith(" - 문진"):
                self.found.append(f"{name}: the title {title!r} does not name the screen")
            # The app's screens keep nothing in the browser that a script can read: no
            # storage, no database, and the session cookie is HttpOnly (ASVS 14.3.3, 10.1.1).
            kept = await page.evaluate(
                "async () => [...Object.keys(localStorage), ...Object.keys(sessionStorage),"
                " ...(await indexedDB.databases()).map((db) => db.name), document.cookie]"
            )
            if any(kept):
                self.found.append(f"{name}: kept in the browser {kept}")
        # A refusal is reported a moment after the act it refuses.
        await page.wait_for_timeout(50)
        self.found.extend(f"{name}: CSP {line}" for line in self.refused)
        self.refused.clear()
        self.checked.append(name)

    async def shot(self, name: str) -> None:
        if self.shots is not None:
            self.shots.mkdir(parents=True, exist_ok=True)
            await self.page.screenshot(path=self.shots / f"{name}.png", full_page=True)


def _screenshot_dir(engine: str) -> Path | None:
    directory = os.environ.get(SCREENSHOT_ENV)
    return Path(directory) if directory and engine == "chromium" else None


async def _context(playwright: Playwright, browser: Browser, device: str | None) -> BrowserContext:
    options: dict[str, Any] = {"ignore_https_errors": True}
    if device == "phone":
        options |= playwright.devices["iPhone 13"]
        del options["default_browser_type"]
    elif device == "narrow":
        options["viewport"] = {"width": 320, "height": 640}
    else:
        options["viewport"] = {"width": 1280, "height": 900}
    return await browser.new_context(**options)


def _password() -> str:
    return secrets.token_urlsafe(24)


async def _log_in(page: Page, username: str, password: str) -> None:
    """Fill Keycloak's login form."""
    await page.locator("#username").fill(username)
    await page.locator("#password").fill(password)
    await page.locator("#kc-login").click()


async def _register(page: Page, username: str, password: str) -> None:
    """Fill Keycloak's registration form, reached from its login page."""
    for selector, text in (
        ("#username", username),
        ("#password", password),
        ("#password-confirm", password),
        ("#email", f"{username}@example.test"),
        ("#firstName", "길동"),
        ("#lastName", "홍"),
    ):
        box = page.locator(selector)
        if await box.count():
            await box.fill(text)
    await page.locator('#kc-register-form [type="submit"]').click()


# How many rows the header's menu items take: their vertical middles, to the pixel.
_MENU_ROWS: Final = (
    "() => new Set([...document.querySelectorAll('.shell-nav > *')].map((e) =>"
    " { const r = e.getBoundingClientRect(); return Math.round(r.top + r.height / 2); })).size"
)


def _heading(page: Page, name: str) -> Locator:
    return page.get_by_role("heading", name=name, exact=True)


async def _show_tab(page: Page, narrow: bool, name: str) -> None:
    """On a narrow screen the conversation and the form are tabs."""
    if narrow:
        await page.get_by_role("tab", name=re.compile(f"^{name}")).click()


async def _visit(watch: Watch, site: Site, models: Models, *, narrow: bool, label: str) -> None:
    """A new patient's whole visit."""
    page = watch.page
    username, password = f"web-{secrets.token_hex(6)}", _password()
    box = page.get_by_role("textbox", name="보낼 말")
    counselor = page.locator(".bubble--counselor")
    bubbles = page.locator(".bubble")
    selected = page.locator('.paper [data-selected="true"]')

    # Not logged in; then a new account on Keycloak's Korean pages.
    await page.goto(watch.base_url + "/")
    await expect(page.get_by_role("link", name="로그인")).to_be_visible()
    await watch.screen("login")
    await watch.shot(f"welcome-{label}")
    await page.get_by_role("link", name="로그인").click()
    await expect(page.locator("#kc-login")).to_be_visible()
    await expect(page.locator("html")).to_have_attribute("lang", "ko")
    await expect(page.locator("#kc-login")).to_contain_text("로그인")
    await watch.screen("keycloak-login")
    await watch.shot(f"keycloak-login-{label}")
    await _log_in(page, username, password)  # No such user yet.
    await expect(page.get_by_text("잘못된 사용자 이름 또는 비밀번호")).to_be_visible()
    await watch.screen("keycloak-login-wrong")
    await watch.shot(f"keycloak-login-wrong-{label}")
    await page.locator("#kc-registration a").click()
    await expect(page.locator("#password-confirm")).to_be_visible()
    await watch.screen("keycloak-register")
    await watch.shot(f"keycloak-register-{label}")
    await _register(page, username, password)

    # Waiting for approval.
    await expect(page.get_by_text("관리자 승인 후 이용할 수 있습니다.")).to_be_visible()
    await watch.screen("not-approved")
    await watch.shot(f"not-approved-{label}")
    await page.get_by_role("button", name="로그아웃").click()
    await expect(page.get_by_role("link", name="로그인")).to_be_visible()

    admin = site.keycloak.admin
    user_id = admin.get_user_id(username)
    assert user_id is not None
    admin.assign_realm_roles(user_id, [admin.get_realm_role(PATIENT_ROLE)])

    await page.get_by_role("link", name="로그인").click()
    await _log_in(page, username, password)
    await expect(page.get_by_text("아직 문진이 없습니다.")).to_be_visible()
    await watch.screen("sessions-empty")
    await watch.shot(f"start-{label}")
    if narrow:
        # On a phone the menu and the logout share one row under the brand: two rows in all.
        rows = await page.evaluate(_MENU_ROWS)
        if rows != 1:
            watch.found.append(f"sessions-empty: the menu takes {rows} rows")

    # A session: the counselor speaks first, and the reply grows as it comes.
    models.b.queue(FakeReply(chunks=list(GREETING), chunk_delay=1.5))
    await page.get_by_role("button", name="새 문진 시작").click()
    await expect(counselor).to_have_text(f"상담원: {GREETING[0]}")
    await expect(page.get_by_role("button", name="보내기")).to_be_disabled()
    await expect(counselor).to_have_text("상담원: " + "".join(GREETING))
    await expect(page.get_by_test_id("announcer")).to_have_text("".join(GREETING))
    await watch.screen("session-start")

    # An answer: the form shows it.
    await _show_tab(page, narrow, "문진표")
    await expect(page.locator(".paper")).to_be_visible()
    await expect(selected).to_have_count(0)
    await _show_tab(page, narrow, "대화")
    models.a.queue(FakeReply(chunks=[FIRST_ANSWER.output.model_dump_json()]))
    models.b.queue(FakeReply(chunks=[SECOND_REPLY]))
    await box.fill(ANSWER)
    await box.press("Enter")
    await expect(bubbles).to_have_count(3)
    await expect(counselor.last).to_have_text(f"상담원: {SECOND_REPLY}")
    await _show_tab(page, narrow, "문진표")
    await expect(selected.first).to_be_visible()
    answered_options = await selected.count()
    await watch.screen("session-form")
    await _show_tab(page, narrow, "대화")

    asked = "Q1.D02"
    second = next_turn(asked, *(answered(f.key, True) for f in NATIONAL.item(asked).fields))
    models.a.queue(FakeReply(chunks=[second.output.model_dump_json()]))
    models.b.queue(FakeReply(chunks=[THIRD_REPLY]))
    await box.fill(MORE)
    await page.get_by_role("button", name="보내기").click()
    await expect(counselor.last).to_have_text(f"상담원: {THIRD_REPLY}")
    await _show_tab(page, narrow, "문진표")
    await expect(selected).not_to_have_count(answered_options)
    assert await selected.count() > answered_options
    if narrow:
        await watch.shot(f"session-form-tab-{label}")
    await _show_tab(page, narrow, "대화")
    await expect(box).to_be_visible()
    await watch.shot(f"session-chat-tab-{label}" if narrow else f"session-{label}")
    await watch.screen("session-chat")

    # A turn that fails leaves no trace but the words, back in the box.
    models.a.queue(FakeReply(chunks=[BROKEN_JSON]), FakeReply(chunks=[BROKEN_JSON]))
    await box.fill(LOST)
    await box.press("Enter")
    await expect(page.get_by_text(FAILED_TURN)).to_be_visible()
    await expect(bubbles).to_have_count(5)
    await expect(box).to_have_value(LOST)
    await watch.screen("session-failed-turn")
    await watch.shot(f"failed-turn-{label}")
    session_url = page.url

    # Two more failures in a row stop the session: the box gives way to why.
    send = page.get_by_role("button", name="보내기")
    for last in (False, True):
        models.a.queue(FakeReply(chunks=[BROKEN_JSON]), FakeReply(chunks=[BROKEN_JSON]))
        await box.press("Enter")
        if not last:
            await expect(send).to_be_enabled()
    await expect(page.get_by_text("문진이 중단되었습니다", exact=False)).to_be_visible()
    await expect(box).to_have_count(0)
    await watch.screen("session-aborted")

    # The list, the result screen, and deleting.
    await page.get_by_role("link", name="문진 목록").click()
    rows = page.locator(".rows > li")
    await expect(rows).to_have_count(1)
    await expect(rows.locator("time")).to_contain_text(KOREAN_HALF_DAY)
    await expect(rows).to_contain_text(THIRD_REPLY)
    await watch.screen("sessions")
    await watch.shot(f"sessions-{label}")
    await page.get_by_role("link", name="문진표 보기").click()
    await expect(_heading(page, "문진표")).to_be_visible()
    await expect(selected.first).to_be_visible()
    await watch.screen("result")
    await watch.shot(f"result-{label}")
    await page.get_by_role("link", name="문진 목록").click()
    await page.get_by_role("button", name="삭제").click()
    dialog = page.get_by_role("dialog")
    await expect(dialog).to_be_visible()
    await watch.screen("delete-dialog")
    await watch.shot(f"delete-dialog-{label}")
    await dialog.get_by_role("button", name="삭제", exact=True).click()
    await expect(page.get_by_text("아직 문진이 없습니다.")).to_be_visible()
    await page.goto(session_url)
    await expect(_heading(page, "이 문진은 없습니다")).to_be_visible()
    await watch.screen("session-gone")

    await _keys(watch, site, label=label)
    await _expiry_and_logout(watch, username, password)


async def _issue(page: Page, name: str) -> tuple[str, str]:
    """Issue a key and return the client ID and secret shown."""
    await page.get_by_role("textbox", name="키 이름").fill(name)
    await page.get_by_role("button", name="키 발급").click()
    await expect(_heading(page, "새 키의 비밀값")).to_be_visible()
    shown = page.get_by_role("region", name="새 키의 비밀값")
    client_id = (await shown.locator(".key-id").inner_text()).strip()
    secret = (await shown.locator(".secret-value").inner_text()).strip()
    assert client_id.startswith("key-")
    assert len(secret) >= 32
    return client_id, secret


async def _use_key(site: Site, base_url: str, client_id: str, secret: str) -> None:
    """What a program does with what the screen showed: a Keycloak token by client
    credentials, then the API."""
    token = await asyncio.to_thread(site.keycloak.client_token, client_id, secret)
    bearer = {"Authorization": f"Bearer {token['access_token']}"}
    # The app's certificate is the test's own.
    async with httpx.AsyncClient(base_url=base_url, verify=False) as api:
        response = await api.get("/api/v1/sessions", headers=bearer)
    assert response.status_code == 200, response.text


async def _keys(watch: Watch, site: Site, *, label: str) -> None:
    page = watch.page
    rows = page.locator(".rows > li")
    await page.get_by_role("link", name="API 키").click()
    await expect(page.get_by_text("발급한 키가 없습니다.")).to_be_visible()
    await watch.screen("keys-empty")

    # The secret shows once. With the client ID beside it, it works.
    client_id, secret = await _issue(page, "가정 혈압계")
    await expect(rows.locator("time")).to_contain_text(KOREAN_HALF_DAY)
    await expect(rows.locator(".key-id")).to_have_text(client_id)
    await _use_key(site, watch.base_url, client_id, secret)
    await watch.screen("keys-secret")
    await watch.shot(f"keys-{label}")
    await page.get_by_role("link", name="문진 목록").click()
    await expect(_heading(page, "문진 목록")).to_be_visible()
    await page.get_by_role("link", name="API 키").click()
    await expect(rows).to_have_count(1)
    await expect(page.get_by_text(secret)).to_have_count(0)
    # The client ID stays to be read again.
    await expect(rows.locator(".key-id")).to_have_text(client_id)

    # A browser may keep a left page whole for "back" (Playwright's engines never do), so the
    # built app has to drop the secret on `pagehide` itself.
    _, second = await _issue(page, "두 번째 키")
    await page.evaluate("dispatchEvent(new PageTransitionEvent('pagehide', {persisted: true}))")
    await expect(page.get_by_text(second)).to_have_count(0)

    # Off to the account console and back: the secret does not come back with the page.
    _, third = await _issue(page, "세 번째 키")
    entries = await page.evaluate("history.length")
    await page.get_by_role("link", name="계정 설정", exact=True).click()
    await expect(page).to_have_url(re.compile("/realms/openit/account"))
    await expect(_heading(page, "개인 정보")).to_be_visible()
    await expect(page.locator("html")).to_have_attribute("lang", "ko")
    await watch.screen("keycloak-account")
    # The console's own sign-in adds history entries; go back over all of them at once.
    await page.evaluate("(entries) => history.go(entries - history.length)", entries)
    await expect(_heading(page, "API 키")).to_be_visible()
    await expect(rows).to_have_count(3)
    await expect(page.get_by_text(third)).to_have_count(0)
    await expect(_heading(page, "새 키의 비밀값")).to_have_count(0)

    # Revoking them all.
    for remaining in (2, 1, 0):
        await rows.first.get_by_role("button", name="폐기").click()
        dialog = page.get_by_role("dialog")
        await expect(dialog).to_be_visible()
        if remaining == 2:
            await watch.screen("revoke-dialog")
        await dialog.get_by_role("button", name="폐기", exact=True).click()
        await expect(rows).to_have_count(remaining)
    await expect(page.get_by_text("발급한 키가 없습니다.")).to_be_visible()


async def _expiry_and_logout(watch: Watch, username: str, password: str) -> None:
    page = watch.page
    # A login the server no longer knows: the screen is cleared and offers a new one.
    await page.context.clear_cookies()
    await page.get_by_role("link", name="문진 목록").click()
    await expect(_heading(page, "로그인이 끝났습니다")).to_be_visible()
    await watch.screen("expired")
    await page.get_by_role("link", name="다시 로그인").click()
    await _log_in(page, username, password)
    await expect(_heading(page, "문진 목록")).to_be_visible()

    # A second tab of the same login. A logout that cannot reach the server clears both.
    other = await page.context.new_page()
    await other.goto(watch.base_url + "/keys")
    await expect(_heading(other, "API 키")).to_be_visible()
    await page.route("**/auth/logout", lambda route: route.abort())
    await page.get_by_role("button", name="로그아웃").click()
    unconfirmed = "로그아웃을 확인하지 못했습니다"
    await expect(_heading(page, unconfirmed)).to_be_visible()
    await expect(_heading(page, "문진 목록")).to_have_count(0)
    await expect(_heading(other, unconfirmed)).to_be_visible()
    await watch.screen("logout-unconfirmed")

    # Trying again with the connection back ends the login, and the other tab hears of it.
    await page.unroute("**/auth/logout")
    await page.get_by_role("button", name="다시 로그아웃").click()
    await expect(page.get_by_role("link", name="로그인")).to_be_visible()
    await expect(_heading(other, "로그인이 끝났습니다")).to_be_visible()
    await other.close()
    assert page.url == watch.base_url + "/"
    await page.goto(watch.base_url + "/keys")
    await expect(page.get_by_role("link", name="로그인")).to_be_visible()
    await page.goto(watch.base_url + "/login-error")
    await expect(_heading(page, "로그인을 마치지 못했습니다")).to_be_visible()
    await watch.screen("login-error")


RUNS: Final = [
    *((name, None) for name in BROWSERS),
    ("chromium", "phone"),
    ("chromium", "narrow"),
]


@pytest.mark.parametrize(("engine", "device"), RUNS, ids=[f"{e}-{d}" if d else e for e, d in RUNS])
async def test_a_patients_whole_visit(
    engine: str,
    device: str | None,
    browser_server: str,
    site: Site,
    web_dist: Path,
    postgres_url: str,
) -> None:
    label = {None: "pc", "phone": "phone", "narrow": "320"}[device]
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        models = Models(a, b)
        with _running_app(site, postgres_url, web_dist, models) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, engine, browser_server)
                try:
                    context = await _context(playwright, browser, device)
                    watch = await Watch.on(context, base, _screenshot_dir(engine))
                    try:
                        await _visit(watch, site, models, narrow=device is not None, label=label)
                    finally:
                        # What the screens showed so far explains a step that failed.
                        print("\n".join(watch.found))
                finally:
                    await browser.close()
    assert watch.found == []
    assert len(watch.checked) >= 20


# Keyboard only (WCAG 2.1.1, 2.1.2, 2.4.7).

_FOCUSED: Final = "(element) => element === document.activeElement"
_RING: Final = (
    "() => { const s = getComputedStyle(document.activeElement);"
    " return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0; }"
)


@dataclass(frozen=True)
class Keyboard:
    """Moves with Tab alone, and requires a visible focus ring where it arrives."""

    page: Page
    engine: str

    async def reach(self, target: Locator, *, back: bool = False) -> None:
        # Safari's Tab skips links; with Option it visits them, as Playwright's WebKit does.
        key = "Alt+Tab" if self.engine == "webkit" else "Tab"
        if back:
            key = f"Shift+{key}"
        await expect(target).to_be_visible()
        for _ in range(60):
            if await target.evaluate(_FOCUSED):
                assert await self.page.evaluate(_RING), f"no focus ring on {target}"
                return
            await self.page.keyboard.press(key)
        raise AssertionError(f"Tab never reached {target}")

    async def press(self, target: Locator, key: str = "Enter") -> None:
        await self.reach(target)
        await self.page.keyboard.press(key)

    async def write(self, target: Locator, text: str) -> None:
        await self.reach(target)
        await self.page.keyboard.type(text)


async def _keyboard_visit(
    watch: Watch, site: Site, models: Models, engine: str, *, narrow: bool
) -> None:
    page = watch.page
    keys = Keyboard(page, engine)
    username, password = f"keys-{secrets.token_hex(6)}", _password()
    site.keycloak.make_user(username, password, [PATIENT_ROLE])

    await page.goto(watch.base_url + "/")
    await keys.press(page.get_by_role("link", name="로그인"))
    await expect(page.locator("#kc-login")).to_be_visible()
    await expect(page.locator("#username")).to_be_focused()
    await page.keyboard.type(username)
    await page.keyboard.press("Tab")
    await expect(page.locator("#password")).to_be_focused()
    await page.keyboard.type(password)
    await page.keyboard.press("Enter")

    models.b.queue(FakeReply(chunks=list(GREETING)))
    await keys.press(page.get_by_role("button", name="새 문진 시작"))
    box = page.get_by_role("textbox", name="보낼 말")
    counselor = page.locator(".bubble--counselor")
    await expect(counselor).to_have_text("상담원: " + "".join(GREETING))
    models.a.queue(FakeReply(chunks=[FIRST_ANSWER.output.model_dump_json()]))
    models.b.queue(FakeReply(chunks=[SECOND_REPLY]))
    await keys.write(box, ANSWER)
    await page.keyboard.press("Enter")
    await expect(counselor.last).to_have_text(f"상담원: {SECOND_REPLY}")
    # Sending keeps the patient in the box.
    await expect(box).to_be_focused()

    if narrow:
        chat_tab = page.get_by_role("tab", name=re.compile("^대화"))
        await keys.reach(chat_tab, back=True)
        await page.keyboard.press("ArrowRight")
        await expect(page.locator(".paper")).to_be_visible()
        # At 320 px the disease table does not fit: the keyboard reaches its box and scrolls.
        table = page.get_by_role("group", name=re.compile("좌우로 넘겨 보는 표$")).first
        await keys.reach(table)
        before = await table.evaluate("(box) => box.scrollLeft")
        hidden = await table.evaluate("(box) => box.scrollWidth - box.clientWidth")
        assert hidden - before > 1
        for _ in range(20):
            await page.keyboard.press("ArrowRight")
        await page.wait_for_timeout(500)  # Engines scroll smoothly.
        # The keyboard got to the far side of the table.
        assert await table.evaluate("(box) => box.scrollLeft") >= hidden - 1
        await keys.reach(page.get_by_role("tab", name="문진표"), back=True)
        await page.keyboard.press("ArrowLeft")
        await expect(box).to_be_visible()
    else:
        # The form scrolls on its own: the keyboard reaches it.
        await keys.reach(page.get_by_role("region", name="문진표"))

    await keys.reach(page.get_by_role("link", name="문진 목록"), back=True)
    await page.keyboard.press("Enter")
    await keys.press(page.get_by_role("button", name="삭제"))
    dialog = page.get_by_role("dialog")
    await expect(dialog).to_be_visible()
    await page.keyboard.press("Escape")
    await expect(dialog).to_have_count(0)
    await expect(page.get_by_role("button", name="삭제")).to_be_focused()
    await page.keyboard.press("Enter")
    await keys.press(dialog.get_by_role("button", name="삭제", exact=True))
    await expect(page.get_by_text("아직 문진이 없습니다.")).to_be_visible()
    await expect(_heading(page, "문진 목록")).to_be_focused()

    await keys.reach(page.get_by_role("link", name="API 키"), back=True)
    await page.keyboard.press("Enter")
    await expect(page.get_by_text("발급한 키가 없습니다.")).to_be_visible()
    await keys.write(page.get_by_role("textbox", name="키 이름"), "키보드")
    await page.keyboard.press("Enter")
    await expect(_heading(page, "새 키의 비밀값")).to_be_focused()
    await keys.press(page.get_by_role("button", name="닫기"))
    await expect(page.get_by_role("textbox", name="키 이름")).to_be_focused()
    await keys.press(page.get_by_role("button", name="폐기"))
    await keys.press(page.get_by_role("dialog").get_by_role("button", name="폐기", exact=True))
    await expect(page.get_by_text("발급한 키가 없습니다.")).to_be_visible()

    await keys.press(page.get_by_role("button", name="로그아웃"))
    await expect(page.get_by_role("link", name="로그인")).to_be_visible()


KEYBOARD_RUNS: Final = [*((name, None) for name in BROWSERS), ("chromium", "narrow")]


@pytest.mark.parametrize(
    ("engine", "device"),
    KEYBOARD_RUNS,
    ids=[f"{e}-{d}" if d else e for e, d in KEYBOARD_RUNS],
)
async def test_everything_works_with_the_keyboard_alone(
    engine: str,
    device: str | None,
    browser_server: str,
    site: Site,
    web_dist: Path,
    postgres_url: str,
) -> None:
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        models = Models(a, b)
        with _running_app(site, postgres_url, web_dist, models) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, engine, browser_server)
                try:
                    context = await _context(playwright, browser, device)
                    watch = await Watch.on(context, base)
                    await _keyboard_visit(watch, site, models, engine, narrow=device is not None)
                finally:
                    await browser.close()
    assert watch.found == []
    assert watch.refused == []


# Answering a finished item again (Q97).

REVISIT_REPLY: Final = "뇌졸중(중풍) 진단을 받으신 적이 있는지 다시 여쭐게요."
AGAIN_REPLY: Final = "네, 고쳐 두었습니다. 다음 문항입니다."


async def _revisit(watch: Watch, a: FakeOpenAIServer, b: FakeOpenAIServer) -> None:
    page = watch.page
    requests: list[str] = []
    page.on("request", lambda request: requests.append(f"{request.method} {request.url}"))

    def posted() -> list[str]:
        return [r.rsplit("/", 1)[-1] for r in requests if r.startswith("POST ")]

    box = page.get_by_role("textbox", name="보낼 말")
    counselor = page.locator(".bubble--counselor")
    current = page.locator('.paper tr[aria-current="true"]')

    # The first item answered: it is finished, and the form offers it again.
    a.queue(FakeReply(chunks=[FIRST_ANSWER.output.model_dump_json()]))
    b.queue(FakeReply(chunks=[SECOND_REPLY]))
    await box.fill(ANSWER)
    await box.press("Enter")
    await expect(counselor.last).to_have_text(f"상담원: {SECOND_REPLY}")
    await expect(current.first).to_contain_text("심근경색/협심증")
    toggle = page.get_by_role("button", name="1번 뇌졸중(중풍) 다시 답하기")
    await expect(toggle).to_be_visible()
    await page.wait_for_load_state("networkidle")
    requests.clear()
    asked_a, asked_b = len(a.requests), len(b.requests)

    # Pressing the row's button only opens the question beside it; Escape and 닫기 close it.
    confirmation = page.get_by_role("group", name=re.compile("이 문항을 다시 답할까요"))
    await toggle.click()
    await expect(confirmation).to_be_visible()
    await expect(confirmation).to_contain_text("지금 답")
    await expect(confirmation).to_be_focused()
    await watch.screen("revisit-confirm")
    await watch.shot("revisit-confirm")
    await page.keyboard.press("Escape")
    await expect(confirmation).to_have_count(0)
    await expect(toggle).to_be_focused()
    await page.keyboard.press("Enter")
    await expect(confirmation).to_be_visible()
    await confirmation.get_by_role("button", name="닫기").click()
    await expect(confirmation).to_have_count(0)
    await page.wait_for_timeout(300)
    assert posted() == []
    assert (len(a.requests), len(b.requests)) == (asked_a, asked_b)

    # The confirmation's button: the counselor asks the item again; A is not asked.
    first, _, rest = REVISIT_REPLY.partition(" ")
    b.queue(FakeReply(chunks=[f"{first} ", rest]))
    await toggle.click()
    await confirmation.get_by_role("button", name="이 문항 다시 답하기").click()
    patient = page.locator(".bubble--patient").last
    await expect(patient).to_have_text("나: 뇌졸중(중풍) 다시 답할게요")
    await expect(counselor.last).to_have_text(f"상담원: {REVISIT_REPLY}")
    await expect(box).to_be_focused()
    await expect(current.first).to_contain_text("뇌졸중(중풍)")
    await expect(toggle).to_have_count(0)
    assert posted() == ["revisit"]
    assert len(a.requests) == asked_a
    await watch.screen("revisit-asked")

    # The new answer; then the first open item again.
    fields = NATIONAL.item("Q1.D01").fields
    again = next_turn("Q1.D01", *(answered(f.key, True) for f in fields))
    a.queue(FakeReply(chunks=[again.output.model_dump_json()]))
    b.queue(FakeReply(chunks=[AGAIN_REPLY]))
    await box.fill(MORE)
    await box.press("Enter")
    await expect(counselor.last).to_have_text(f"상담원: {AGAIN_REPLY}")
    await expect(current.first).to_contain_text("심근경색/협심증")
    await expect(toggle).to_be_visible()
    await watch.screen("revisit-answered")


async def test_a_patient_revisits_an_item(
    browser_server: str, site: Site, web_dist: Path, postgres_url: str
) -> None:
    """A finished item is asked again only after the confirmation's own button: pressing the
    row's button shows the current answer and sends nothing. The counselor asks it again,
    the patient answers, and the conversation goes on at the first open item. One engine."""
    username, password = f"revisit-{secrets.token_hex(6)}", _password()
    site.keycloak.make_user(username, password, [PATIENT_ROLE])
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        with _running_app(site, postgres_url, web_dist, Models(a, b)) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, "chromium", browser_server)
                try:
                    context = await _context(playwright, browser, None)
                    watch = await Watch.on(context, base, _screenshot_dir("chromium"))
                    await _start_visit(watch, a, b, username, password)
                    await _revisit(watch, a, b)
                finally:
                    await browser.close()
    assert watch.found == []


# The idle limit.


@pytest.mark.parametrize("engine", BROWSERS)
async def test_an_idle_screen_clears_itself_without_asking_the_server(
    engine: str, browser_server: str, site: Site, web_dist: Path, postgres_url: str
) -> None:
    """The browser's clock is moved towards and past the server's 30 idle minutes. The
    screen warns first, and going on starts them anew (WCAG 2.2.1); then it clears itself
    (ASVS 14.3.1)."""
    username, password = f"idle-{secrets.token_hex(6)}", _password()
    site.keycloak.make_user(username, password, [PATIENT_ROLE])
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        with _running_app(site, postgres_url, web_dist, Models(a, b)) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, engine, browser_server)
                try:
                    context = await _context(playwright, browser, None)
                    watch = await Watch.on(context, base)
                    page = watch.page
                    await page.clock.install()
                    await page.goto(base + "/")
                    await page.get_by_role("link", name="로그인").click()
                    await _log_in(page, username, password)
                    b.queue(FakeReply(chunks=list(GREETING)))
                    await page.get_by_role("button", name="새 문진 시작").click()
                    greeting = page.get_by_text("".join(GREETING)).first
                    await expect(greeting).to_be_visible()
                    # The form is read again after the turn; then the screen is at rest.
                    await expect(page.get_by_role("button", name="보내기")).to_be_disabled()
                    await page.wait_for_load_state("networkidle")

                    go_on = page.get_by_role("button", name="계속 이용")
                    await expect(go_on).to_have_count(0)
                    await page.clock.fast_forward(26 * 60 * 1000)
                    await expect(page.get_by_role("alert")).to_contain_text(KOREAN_HALF_DAY)
                    await watch.screen("idle-warning")
                    await go_on.click()
                    await expect(go_on).to_have_count(0)
                    await page.wait_for_load_state("networkidle")
                    asked: list[str] = []
                    page.on("request", lambda request: asked.append(request.url))

                    await page.clock.fast_forward(29 * 60 * 1000)
                    await expect(page.locator(".bubble--counselor")).to_have_count(1)
                    await page.clock.fast_forward(2 * 60 * 1000)

                    await expect(_heading(page, "로그인이 끝났습니다")).to_be_visible()
                    await expect(page.locator(".bubble, .paper")).to_have_count(0)
                    assert asked == []
                    await watch.screen("idle-expired")
                finally:
                    await browser.close()
    assert watch.found == []


# The part 1 hardening of the session end.

TWO_ENGINES: Final = ("chromium", "firefox")


async def _start_visit(
    watch: Watch, a: FakeOpenAIServer, b: FakeOpenAIServer, username: str, password: str
) -> None:
    """Log in and open a new questionnaire, then wait until the screen is at rest."""
    del a
    page = watch.page
    await page.goto(watch.base_url + "/")
    await page.get_by_role("link", name="로그인").click()
    await _log_in(page, username, password)
    b.queue(FakeReply(chunks=list(GREETING)))
    await page.get_by_role("button", name="새 문진 시작").click()
    await expect(page.get_by_text("".join(GREETING)).first).to_be_visible()
    await expect(page.get_by_role("button", name="보내기")).to_be_disabled()
    await page.wait_for_load_state("networkidle")


@pytest.mark.parametrize("engine", TWO_ENGINES)
async def test_a_newer_login_clears_the_older_tab(
    engine: str, browser_server: str, site: Site, web_dist: Path, postgres_url: str
) -> None:
    """On a shared browser the next person's login must not leave the first person's
    questionnaire on screen in another tab (ASVS 14.3.1)."""
    username, password = f"swap-{secrets.token_hex(6)}", _password()
    site.keycloak.make_user(username, password, [PATIENT_ROLE])
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        with _running_app(site, postgres_url, web_dist, Models(a, b)) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, engine, browser_server)
                try:
                    context = await _context(playwright, browser, None)
                    watch = await Watch.on(context, base)
                    first = watch.page
                    await _start_visit(watch, a, b, username, password)
                    await expect(first.locator(".bubble")).not_to_have_count(0)

                    # The next person (here, the same account) logs in on this browser.
                    second = await context.new_page()
                    await second.goto(base + "/auth/login?next=%2F")
                    # Keycloak knows the account already and asks for the password alone.
                    await second.locator("#password").fill(password)
                    await second.locator("#kc-login").click()
                    await expect(_heading(second, "문진 목록")).to_be_visible()

                    await expect(_heading(first, "화면이 오래되었습니다")).to_be_visible()
                    await expect(first.locator(".bubble, .paper")).to_have_count(0)
                    await expect(_heading(second, "문진 목록")).to_be_visible()
                finally:
                    await browser.close()
    assert watch.found == []


@pytest.mark.parametrize("engine", TWO_ENGINES)
async def test_the_expiry_warning_leaves_the_tabs_and_the_questions_reachable(
    engine: str, browser_server: str, site: Site, web_dist: Path, postgres_url: str
) -> None:
    """At 390 px the tab row does not sit behind the warning, even on a scrolled page, and a
    delete question that is open when the warning appears does not stay over it (WCAG 2.4.11)."""
    username, password = f"warn-{secrets.token_hex(6)}", _password()
    site.keycloak.make_user(username, password, [PATIENT_ROLE])
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        with _running_app(site, postgres_url, web_dist, Models(a, b)) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, engine, browser_server)
                try:
                    context = await browser.new_context(
                        ignore_https_errors=True, viewport={"width": 390, "height": 700}
                    )
                    watch = await Watch.on(context, base)
                    page = watch.page
                    await page.clock.install()
                    await _start_visit(watch, a, b, username, password)

                    tabs = page.get_by_role("tablist", name="보기")
                    await expect(tabs).to_be_visible()
                    # Make the page long and scroll it, as a long conversation would.
                    await page.evaluate(
                        "() => { document.body.style.minHeight = '3000px'; scrollTo(0, 400); }"
                    )
                    go_on = page.get_by_role("button", name="계속 이용")
                    await page.clock.fast_forward(26 * 60 * 1000)
                    await expect(go_on).to_be_visible()
                    warning = page.locator(".session-warning")
                    assert await tabs.evaluate("e => getComputedStyle(e).position") == "static"
                    for scroll in (400, 0):
                        await page.evaluate(f"() => window.scrollTo(0, {scroll})")
                        warned = await warning.bounding_box()
                        row = await tabs.bounding_box()
                        assert warned is not None and row is not None
                        covered = (
                            row["y"] < warned["y"] + warned["height"]
                            and row["y"] + row["height"] > warned["y"]
                        )
                        assert not covered, (scroll, warned, row)
                    await go_on.click()
                    await expect(go_on).to_have_count(0)
                    await page.wait_for_load_state("networkidle")

                    # A delete question open when the warning appears gives way to it.
                    await page.evaluate("() => window.scrollTo(0, 0)")
                    await page.get_by_role("link", name="문진 목록").click()
                    await page.get_by_role("button", name="삭제").click()
                    dialog = page.get_by_role("dialog")
                    await expect(dialog).to_be_visible()
                    await page.clock.fast_forward(26 * 60 * 1000)
                    await expect(go_on).to_be_visible()
                    await expect(dialog).to_have_count(0)
                    await go_on.click()
                    await expect(go_on).to_have_count(0)
                    await expect(page.get_by_role("button", name="삭제")).to_be_visible()
                finally:
                    await browser.close()
    assert watch.found == []


# The checks themselves.


@pytest.mark.parametrize("engine", BROWSERS)
async def test_the_checks_can_fail(
    engine: str, browser_server: str, site: Site, web_dist: Path, postgres_url: str
) -> None:
    """A screen with no finding means something only if a bad screen gives one."""
    await upgrade_to_head(postgres_url)
    async with FakeOpenAIServer() as a, FakeOpenAIServer() as b:
        with _running_app(site, postgres_url, web_dist, Models(a, b)) as base:
            async with async_playwright() as playwright:
                browser = await connect(playwright, engine, browser_server)
                try:
                    context = await _context(playwright, browser, None)
                    watch = await Watch.on(context, base)
                    await watch.page.goto(base + "/")
                    await expect(watch.page.get_by_role("link", name="로그인")).to_be_visible()
                    await watch.screen("clean")
                    clean = list(watch.found)
                    await watch.page.evaluate(
                        """() => {
                          const style = document.createElement('style');
                          style.textContent = 'body { color: red }';
                          document.head.append(style);
                          document.querySelector('main').append(document.createElement('img'));
                          const wide = document.createElement('div');
                          wide.setAttribute('id', 'wide');
                          document.body.append(wide);
                          wide.style.width = '4000px';
                          wide.textContent = 'wide';
                          wide.style.color = '#eeeeee';
                          localStorage.setItem('left-behind', '1');
                        }"""
                    )
                    await watch.screen("broken")
                    # The same bad screen under a name that gets Firefox's reduced axe run.
                    await watch.screen("broken-after-chat")
                finally:
                    await browser.close()
    assert clean == []
    assert any(line.startswith("broken: axe image-alt") for line in watch.found), watch.found
    assert any(line.startswith("broken: axe color-contrast") for line in watch.found)
    # Contrast is checked on every screen of every engine; Firefox checks nothing else there.
    later = [line for line in watch.found if line.startswith("broken-after-chat: axe")]
    assert any("color-contrast" in line for line in later), watch.found
    assert any("image-alt" in line for line in later) == (engine != "firefox"), watch.found
    assert any("CSP" in line and "style-src" in line for line in watch.found), watch.found
    assert any("wider than the window" in line for line in watch.found), watch.found
    assert any("left-behind" in line for line in watch.found), watch.found
