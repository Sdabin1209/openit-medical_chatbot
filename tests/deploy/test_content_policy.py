"""The content policy on Keycloak's screens (ASVS 3.4.3, 3.4.6; phase 7 part 2 design §7).

The bundle's two realms in real browsers, through the proxy. The screens a patient and an
openit admin meet, and the master realm's login and admin console on the server's own
listener (8443), are driven to their ends: any refusal by a content policy fails, and so
does a screen that does not work.

What the policy blocks: `<base>`, plugins, scripts from another origin or a `data:` URL,
and `eval`, `new Function` and string timers. What it does not block: an inline script, an
event handler attribute or a `javascript:` link that someone gets into a page. Keycloak
26.8.2's screens need `'unsafe-inline'`: the login screens' inline scripts and handlers
hold values of the one login, so no hash holds, and they carry no nonce. Each realm has one
policy, for the consoles too, and both have the same: the openit realm from its file, the
master realm from deploy/keycloak/set-master-url.sh.
"""

import json
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import Any, Final
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from playwright.async_api import (
    BrowserContext,
    ConsoleMessage,
    Error,
    Page,
    Response,
    async_playwright,
    expect,
)

from tests.deploy.compose_support import AUTH_DOMAIN, Bundle, bundle
from tests.deploy.proxy_support import (
    ACCOUNT_CONSOLE,
    ADMIN_CONSOLE,
    APP,
    AUTH,
    MASTER,
    REALM_URL,
    Operator,
    Proxy,
    browsers_on,
    page_open,
    page_register,
    page_sign_in,
)
from tests.support.browser import BROWSERS
from tests.support.docker_probe import docker_unreachable
from tests.support.keycloak import (
    FRAMED_ANCESTORS,
    FRAMED_PAGES,
    FRAMED_POLICY,
    REALM_FILE,
    SCREEN_POLICY,
    new_otp_secret,
    totp,
)

pytestmark = pytest.mark.integration

_TIMEOUT_MS: Final = 30_000
_MARK: Final = "openit-csp-violation"
# Added to every document, frames included, before anything of the page's own.
_REPORT: Final = f"""
document.addEventListener("securitypolicyviolation", (e) => console.warn(
  "{_MARK} " + e.effectiveDirective + " " + e.blockedURI + " "
  + location.pathname + ":" + e.lineNumber + " " + e.sample), true);
"""
# What a browser itself writes to the console when a policy refuses something.
_CSP_WORDS: Final = re.compile(r"content[- ]security[- ]policy", re.IGNORECASE)
_MASTER_CONSOLE: Final = f"{MASTER}/admin/master/console/"
# Errors of the admin console's own, seen under Keycloak's default policy too; the screens
# work all the same. It trips over a password field filled at once (each engine says it its
# own way), and Firefox and WebKit have no "clipboard-write" permission for it to ask about
# on a user's page.
_KNOWN_ERRORS: Final = re.compile(
    r"Cannot read properties of null \(reading 'value'\)"
    r"|currentTarget(\.value'\)| is null)"
    r"|^'clipboard-write' \(value of 'name' member of PermissionDescriptor\)"
    r"|^TypeError: Type error$"
)
# The pages Keycloak's consoles load in a frame.
_FRAMED: Final = re.compile(r"/(login-status-iframe\.html|3p-cookies/step[12]\.html)")


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12]}"


@pytest.fixture(scope="module")
def running(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Bundle]:
    unreachable = docker_unreachable()
    if unreachable is not None:
        pytest.skip(f"the Docker daemon is unreachable: {unreachable}")
    with bundle(tmp_path_factory.mktemp("policy")) as install:
        install.up()
        yield install


@pytest.fixture(scope="module")
def proxy(running: Bundle) -> Proxy:
    return Proxy(running)


@pytest.fixture
def operator(running: Bundle, proxy: Proxy) -> Iterator[Operator]:
    with proxy.client() as client:
        yield Operator(client, running.values["OPENIT_KEYCLOAK_CONFIG_SECRET"])


@pytest.fixture(scope="module")
def browsers(running: Bundle) -> Iterator[str]:
    with browsers_on(running) as endpoint:
        yield endpoint


@dataclass
class Watch:
    """One browser context: what its screens were refused, and the documents it got."""

    context: BrowserContext
    page: Page
    refused: list[str] = field(default_factory=list)
    broken: list[str] = field(default_factory=list)
    documents: list[Response] = field(default_factory=list)
    screens: list[str] = field(default_factory=list)

    @classmethod
    async def on(cls, context: BrowserContext) -> "Watch":
        context.set_default_timeout(_TIMEOUT_MS)
        await context.add_init_script(_REPORT)
        watch = cls(context, await context.new_page())

        def note(message: ConsoleMessage) -> None:
            if message.text.startswith(_MARK) or _CSP_WORDS.search(message.text):
                watch.refused.append(message.text)

        def keep(response: Response) -> None:
            html = "text/html" in response.headers.get("content-type", "")
            if response.url.startswith((f"{AUTH}/", f"{MASTER}/")) and html:
                watch.documents.append(response)

        context.on("console", note)
        context.on("response", keep)

        def failed(error: Error) -> None:
            url = watch.page.url
            console = url.startswith((ADMIN_CONSOLE, _MASTER_CONSOLE))
            known = console and _KNOWN_ERRORS.search(error.message)
            if not known:
                watch.broken.append(f"{url}: {error.message}")

        watch.page.on("pageerror", failed)
        return watch

    async def screen(self, name: str) -> None:
        """The screen as it stands was not refused anything. Wait for it first."""
        await self.page.wait_for_load_state("networkidle")
        # A refusal is reported a moment after the act it refuses.
        await self.page.wait_for_timeout(200)
        assert self.refused == [], (name, self.refused)
        assert self.broken == [], (name, self.broken)
        self.screens.append(name)

    async def policies(self) -> dict[str, set[tuple[str, ...]]]:
        """By path: the Content-Security-Policy lines its documents carried."""
        found: dict[str, set[tuple[str, ...]]] = {}
        for response in self.documents:
            lines = await response.header_values("content-security-policy")
            found.setdefault(urlsplit(response.url).path, set()).add(tuple(lines))
        return found


def _ends_with(path: str) -> Callable[[Response], bool]:
    return lambda response: response.url.endswith(path)


# --- The screens ----------------------------------------------------------------------------


async def _patient(watch: Watch) -> None:
    """Login, a wrong password, registration, the account console and logging out."""
    page = watch.page
    username = _name("patient")
    await page.goto(ACCOUNT_CONSOLE)
    await expect(page.locator("#kc-login")).to_be_visible()
    await watch.screen("login")
    await page_sign_in(page, username)  # No such user yet.
    await expect(page.get_by_text("잘못된 사용자 이름 또는 비밀번호")).to_be_visible()
    await watch.screen("wrong-password")

    await page.locator("#kc-registration a").click()
    await expect(page.locator("#password-confirm")).to_be_visible()
    await watch.screen("registration")
    await page_register(page, username)

    await expect(page.get_by_role("heading", name="개인 정보", exact=True)).to_be_visible()
    await watch.screen("account")
    for path, read, shown in (
        ("account-security/signing-in", "/account/credentials", "로그인"),
        ("account-security/device-activity", "/account/sessions/devices", "기기"),
        ("applications", "/account/applications", "애플리케이션"),
    ):
        async with page.expect_response(_ends_with(read)) as answered:
            await page.goto(ACCOUNT_CONSOLE + path)
        assert (await answered.value).status == 200, path
        await expect(page.locator("main h1")).to_contain_text(shown)
        await watch.screen(f"account {path}")

    # Without an ID token the server asks first.
    await page.goto(f"{REALM_URL}/protocol/openid-connect/logout")
    await expect(page.locator("#kc-logout")).to_be_visible()
    await watch.screen("logout-confirm")
    await page.click("#kc-logout")
    await expect(page.locator("#kc-logout")).to_have_count(0)
    await expect(page.locator("#kc-page-title")).to_contain_text("로그아웃")
    await watch.screen("logged-out")
    await page.goto(ACCOUNT_CONSOLE)
    await expect(page.locator("#kc-login")).to_be_visible()


async def _new_admin(watch: Watch, operator: Operator) -> None:
    """An admin's first login: a new password and an OTP setup, then the console."""
    page = watch.page
    username, temporary = _name("first"), "a temporary passphrase"
    user_id = operator.make_user(username, admin=True)
    operator.request(
        "PUT",
        f"openit/users/{user_id}/reset-password",
        json={"type": "password", "value": temporary, "temporary": True},
    )

    await page.goto(ADMIN_CONSOLE)
    await page_sign_in(page, username, temporary)
    asked: set[str] = set()
    for _ in range(2):  # Keycloak decides the order.
        update = page.locator("#password-new")
        await expect(update.or_(page.locator("#kc-totp-settings-form"))).to_be_visible()
        if await update.count():
            await watch.screen("update-password")
            for selector in ("#password-new", "#password-confirm"):
                await page.fill(selector, "another fifteen letters")  # Not used before.
            await page.click("#kc-submit")
            await expect(update).to_have_count(0)
            asked.add("password")
        else:
            await watch.screen("otp-setup")
            await page.click("#mode-manual")
            await expect(page.locator("#kc-totp-secret-key")).to_be_visible()
            await watch.screen("otp-setup by hand")
            secret = "".join((await page.locator("#kc-totp-secret-key").inner_text()).split())
            await page.fill("#totp", totp(secret))
            await page.fill("#userLabel", "test phone")
            await page.click("#saveTOTPBtn")
            await expect(page.locator("#kc-totp-settings-form")).to_have_count(0)
            asked.add("otp")
    assert asked == {"password", "otp"}
    await expect(page.get_by_test_id("nav-item-users")).to_be_visible()
    await watch.screen("admin-console")
    assert {"otp", "password"} <= set(operator.credential_types(user_id))


async def _admin_at_work(watch: Watch, operator: Operator) -> None:
    """The OTP entry, restarting the login from it, and the admin console's screens."""
    page = watch.page
    username, secret = _name("admin"), new_otp_secret()
    operator.make_user(username, admin=True, otp_secret=secret)
    pending = _name("pending")
    pending_id = operator.make_user(pending)

    await page.goto(ADMIN_CONSOLE)
    await page_sign_in(page, username)
    await expect(page.locator("#otp")).to_be_visible()
    await watch.screen("otp-entry")
    # The button's own event handler takes the login back to its start.
    await page.click("#reset-login")
    await expect(page.locator("#password")).to_be_visible()
    await watch.screen("login restarted")
    await page_sign_in(page, username)
    await page.fill("#otp", totp(secret))
    await page.click("#kc-login")
    await expect(page.get_by_test_id("nav-item-users")).to_be_visible()

    # Approve, a temporary password and the user's other tabs.
    await page_open(page, "nav-item-users", "/ui-ext/brute-force-user")
    await watch.screen("admin users")
    # By its address: the list's first page need not hold the user.
    await page.goto(f"{ADMIN_CONSOLE}#/openit/users/{pending_id}/settings")
    await expect(page.get_by_test_id("view-header")).to_contain_text(pending)
    await watch.screen("admin user")
    await page_open(page, "role-mapping-tab", f"/users/{pending_id}/role-mappings")
    await page.get_by_test_id("add-role-mapping-button").click()
    await page_open(page, "roles-role", "/role-mappings/realm/available")
    row = page.get_by_role("dialog").locator("tbody tr", has_text="patient")
    await row.get_by_role("checkbox").check()
    await watch.screen("admin role dialog")
    async with page.expect_response(lambda r: r.request.method == "POST") as assigned:
        await page.get_by_test_id("assign").click()
    assert (await assigned.value).status == 204
    await page_open(page, "credentials", f"/users/{pending_id}/credentials")
    await page.get_by_test_id("resetPasswordBtn").click()
    for name in ("passwordField", "passwordConfirmationField"):
        await page.get_by_test_id(name).fill("one temporary passphrase")
    await watch.screen("admin password dialog")
    await page.get_by_test_id("confirm").click()
    async with page.expect_response(lambda r: r.url.endswith("/reset-password")) as reset:
        await page.get_by_role("dialog").get_by_test_id("confirm").click()
    assert (await reset.value).status == 204
    for tab, path in (("user-sessions-tab", "/sessions"), ("user-groups-tab", "/groups")):
        await page_open(page, tab, f"/users/{pending_id}{path}")
    for item, path in (
        ("nav-item-groups", "/admin/realms/openit/groups"),
        ("nav-item-roles", "/admin/realms/openit/roles"),
        ("nav-item-user-federation", "/admin/realms/openit/components"),
        ("nav-item-realm-settings", "/admin/realms/openit/"),
    ):
        await page_open(page, item, path)
        await watch.screen(f"admin {item}")


async def _error_page(watch: Watch) -> None:
    page = watch.page
    await page.goto(f"{REALM_URL}/protocol/openid-connect/auth?client_id=no-such-client")
    await expect(page.locator("#kc-error-message")).to_be_visible()
    await watch.screen("error")


_SCREENS: Final = 24


def _assert_policies(policies: dict[str, set[tuple[str, ...]]]) -> None:
    """Every document carried its realm's one policy; the framed ones Keycloak's policy
    without `frame-ancestors` and the proxy's `frame-ancestors 'self'` beside it."""
    framed = {path: lines for path, lines in policies.items() if _FRAMED.search(path)}
    # The consoles loaded the frames they check the login with.
    assert any(path.endswith("/login-status-iframe.html") for path in framed), sorted(policies)
    for path, lines in policies.items():
        expected = (FRAMED_POLICY, FRAMED_ANCESTORS) if path in framed else (SCREEN_POLICY,)
        assert lines == {expected}, (path, lines)


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", BROWSERS)
async def test_every_screen_works_under_the_policy(
    engine: str, browsers: str, operator: Operator
) -> None:
    screens: list[str] = []
    policies: dict[str, set[tuple[str, ...]]] = {}
    async with async_playwright() as playwright:
        browser = await getattr(playwright, engine).connect(browsers)
        try:
            for visit in ("patient", "new admin", "admin", "error"):
                context = await browser.new_context(
                    ignore_https_errors=True, viewport={"width": 1400, "height": 1000}
                )
                watch = await Watch.on(context)
                if visit == "patient":
                    await _patient(watch)
                elif visit == "new admin":
                    await _new_admin(watch, operator)
                elif visit == "admin":
                    await _admin_at_work(watch, operator)
                else:
                    await _error_page(watch)
                assert watch.refused == [] and watch.broken == [], (watch.refused, watch.broken)
                screens += watch.screens
                for path, lines in (await watch.policies()).items():
                    policies.setdefault(path, set()).update(lines)
                await context.close()
        finally:
            await browser.close()

    assert len(screens) == _SCREENS, screens
    _assert_policies(policies)


# --- The master realm, on the server's own listener -------------------------------------------


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/realms/master/account/", 200),
        ("/realms/master/protocol/openid-connect/logout", 200),
        ("/realms/master/protocol/openid-connect/auth?client_id=no-such-client", 400),
        ("/admin/master/console/", 200),
    ],
)
def test_master_answers_carry_the_policy_and_keycloaks_other_headers(
    proxy: Proxy, path: str, status: int
) -> None:
    """ASVS 3.4.3, 3.4.6. The other headers are as the openit realm's file has them, which
    are Keycloak's defaults (test_realm_apply.py)."""
    defaults = json.loads(REALM_FILE.read_text(encoding="utf-8"))["browserSecurityHeaders"]

    answer = proxy.raw("GET", AUTH_DOMAIN, path, port=8443)

    assert answer.status == status, answer.body[:300]
    assert answer.all("Content-Security-Policy") == [SCREEN_POLICY]
    for header, name in (
        ("X-Content-Type-Options", "xContentTypeOptions"),
        ("X-Frame-Options", "xFrameOptions"),
        ("Referrer-Policy", "referrerPolicy"),
        ("X-Robots-Tag", "xRobotsTag"),
    ):
        assert answer.all(header) == [defaults[name]], header
    assert not answer.all("Content-Security-Policy-Report-Only")


@pytest.mark.parametrize("page", FRAMED_PAGES)
@pytest.mark.parametrize(("port", "realm"), [(443, "openit"), (8443, "master"), (8443, "openit")])
def test_the_framed_pages_may_be_framed_by_their_own_origin_only(
    proxy: Proxy, port: int, realm: str, page: str
) -> None:
    """ASVS 3.4.6. Keycloak sends these pages without `frame-ancestors`; the proxy adds a
    policy of its own that allows the same origin only (the consoles that frame them), and
    leaves Keycloak's as it is."""
    answer = proxy.raw(
        "GET", AUTH_DOMAIN, f"/realms/{realm}/protocol/openid-connect/{page}", port=port
    )

    assert answer.status == 200 and not answer.from_proxy, answer.body[:300]
    assert answer.all("Content-Security-Policy") == [FRAMED_POLICY, FRAMED_ANCESTORS]
    assert answer.all("X-Frame-Options") == []


# Other spellings of a framed page's path. nginx sends Keycloak the normalized path, and
# Keycloak serves the page with a trailing slash too (measured on 26.8.2).
_SERVED_SPELLINGS: Final = ("/", "//", "%2F", "/./", "/%2e/")
_OTHER_SPELLINGS: Final = ("/x", "/init", "X")


@pytest.mark.parametrize("page", FRAMED_PAGES)
@pytest.mark.parametrize(
    ("port", "realm"), [(443, "openit"), (443, "master"), (8443, "openit"), (8443, "master")]
)
def test_every_spelling_of_a_framed_page_carries_the_policy(
    proxy: Proxy, port: int, realm: str, page: str
) -> None:
    """A spelling Keycloak serves as the page gets the proxy's policy as well; the others
    are not the page. 8443 serves both realms; 443 refuses every spelling of master's
    (Q94)."""
    base = f"/realms/{realm}/protocol/openid-connect/"
    others = (
        *(page + other for other in _OTHER_SPELLINGS),
        page.upper(),
        page.replace(".html", ".HTML"),
    )
    if (port, realm) == (443, "master"):
        for spelling in (*(page + served for served in _SERVED_SPELLINGS), *others):
            answer = proxy.raw("GET", AUTH_DOMAIN, base + spelling, port=port)
            assert answer.status == 404 and answer.from_proxy, (spelling, answer.status)
        return
    for spelling in _SERVED_SPELLINGS:
        answer = proxy.raw("GET", AUTH_DOMAIN, base + page + spelling, port=port)
        assert answer.status == 200, (spelling, answer.status)
        assert answer.all("Content-Security-Policy") == [FRAMED_POLICY, FRAMED_ANCESTORS], spelling
    for spelling in others:
        answer = proxy.raw("GET", AUTH_DOMAIN, base + spelling, port=port)
        html = any("text/html" in value for value in answer.all("Content-Type"))
        policies = answer.all("Content-Security-Policy")
        assert not (answer.status == 200 and html) or FRAMED_ANCESTORS in policies, (
            spelling,
            answer.status,
            policies,
        )


async def _master_admin(watch: Watch, operator: Operator) -> None:
    """The master login, the admin console's screens for both realms and logging out."""
    page = watch.page
    username = _name("master")
    operator.make_user(username, realm="master", roles=("admin",))

    await page.goto(_MASTER_CONSOLE)
    await expect(page.locator("#kc-login")).to_be_visible()
    await watch.screen("master login")
    await page_sign_in(page, username, "not the password at all")
    # The master realm is not translated.
    await expect(page.get_by_text("Invalid username or password.")).to_be_visible()
    await watch.screen("master wrong-password")
    await page_sign_in(page, username)
    await expect(page.get_by_test_id("nav-item-realms")).to_be_visible()
    await watch.screen("master console")

    async def menu(realm: str) -> None:
        for item, path in (
            ("nav-item-users", f"/admin/realms/{realm}/ui-ext/brute-force-user"),
            ("nav-item-clients", f"/admin/realms/{realm}/clients"),
            ("nav-item-roles", f"/admin/realms/{realm}/roles"),
            ("nav-item-sessions", f"/admin/realms/{realm}/ui-ext/sessions"),
            ("nav-item-authentication", f"/admin/realms/{realm}/"),
            ("nav-item-realm-settings", f"/admin/realms/{realm}"),
        ):
            await page_open(page, item, path)
            await watch.screen(f"master {realm} {item}")

    await menu("master")
    await page_open(page, "nav-item-realms", "/admin/realms")
    await page.locator("a", has_text="openit").first.click()
    await menu("openit")

    await page.goto(f"{MASTER}/realms/master/protocol/openid-connect/logout")
    await expect(page.locator("#kc-logout")).to_be_visible()
    await watch.screen("master logout-confirm")
    await page.click("#kc-logout")
    await expect(page.locator("#kc-logout")).to_have_count(0)
    await watch.screen("master logged-out")


_MASTER_SCREENS: Final = 17


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", BROWSERS)
async def test_the_master_login_and_console_work_under_the_policy(
    engine: str, browsers: str, operator: Operator
) -> None:
    async with async_playwright() as playwright:
        browser = await getattr(playwright, engine).connect(browsers)
        try:
            context = await browser.new_context(
                ignore_https_errors=True, viewport={"width": 1400, "height": 1000}
            )
            watch = await Watch.on(context)
            await _master_admin(watch, operator)
            assert watch.refused == [] and watch.broken == [], (watch.refused, watch.broken)
            assert len(watch.screens) == _MASTER_SCREENS, watch.screens
            _assert_policies(await watch.policies())
        finally:
            await browser.close()


# --- What the policy blocks ------------------------------------------------------------------

# Each probe is something only an attacker would put into a page. The inline script, the
# handler and the link run (`'unsafe-inline'`), which is why the scripts can report.
_PROBE: Final = """
async (elsewhere) => {
  const violations = [];
  document.addEventListener("securitypolicyviolation", (e) => violations.push(
    e.effectiveDirective + " " + e.blockedURI), true);
  const found = window.openitProbe = {};
  const settle = () => new Promise((done) => setTimeout(done, 500));
  // Away from the test tool's own call, inside which Chromium lets `eval` through.
  await settle();
  const add = (attributes, text) => {
    const script = Object.assign(document.createElement("script"), attributes);
    if (text) script.textContent = text;
    document.head.append(script);
  };
  add({}, "openitProbe.inline = true");
  add({src: "data:text/javascript,openitProbe.data=true"});
  add({src: elsewhere});
  add({}, `try { eval("1"); openitProbe.eval = true } catch (e) { openitProbe.eval = e.name }`);
  add({}, `try { new Function("return 1"); openitProbe.Function = true }
           catch (e) { openitProbe.Function = e.name }`);
  add({}, `setTimeout("openitProbe.timer = true", 0)`);
  const image = document.createElement("img");
  image.setAttribute("onerror", "openitProbe.handler = true");
  image.src = "data:,";
  document.body.append(image);
  const link = document.createElement("a");
  link.href = "javascript:void(openitProbe.link = true)";
  document.body.append(link);
  link.click();
  const before = document.baseURI;
  document.head.prepend(Object.assign(document.createElement("base"), {href: elsewhere}));
  const object = document.createElement("object");
  object.data = elsewhere;
  document.body.append(object);
  await settle();
  return {...found, base: document.baseURI === before ? "unchanged" : document.baseURI,
          violations};
}
"""


@pytest.mark.asyncio
@pytest.mark.parametrize("engine", BROWSERS)
async def test_the_policy_is_enforced(engine: str, browsers: str, operator: Operator) -> None:
    """On the login page and in the account console. If `inline`, `handler` or `link`
    stops running, the policy has changed: look at `'unsafe-inline'` again."""
    username = _name("probe")
    operator.patient(username)
    elsewhere = f"{APP}/healthz"  # Another origin than the login server's.
    async with async_playwright() as playwright:
        browser = await getattr(playwright, engine).connect(browsers)
        try:
            context = await browser.new_context(ignore_https_errors=True)
            context.set_default_timeout(_TIMEOUT_MS)
            page = await context.new_page()
            await page.goto(ACCOUNT_CONSOLE)
            for screen in ("login", "account console"):
                if screen == "account console":
                    await page_sign_in(page, username)
                    heading = page.get_by_role("heading", name="개인 정보", exact=True)
                    await expect(heading).to_be_visible()
                else:
                    await expect(page.locator("#kc-login")).to_be_visible()
                await page.wait_for_load_state("networkidle")

                found: dict[str, Any] = await page.evaluate(_PROBE, elsewhere)

                violations = found.pop("violations")
                assert found == {
                    "inline": True,  # Not blocked.
                    "handler": True,  # Not blocked.
                    "link": True,  # Not blocked.
                    "eval": "EvalError",
                    "Function": "EvalError",
                    "base": "unchanged",
                }, (screen, found, violations)
                for directive, target in (
                    ("base-uri", APP),
                    ("object-src", APP),
                    ("script-src-elem", APP),  # The other origin's script.
                    ("script-src-elem", "data"),
                    ("script-src", "eval"),
                ):
                    assert any(line.startswith(f"{directive} {target}") for line in violations), (
                        directive,
                        target,
                        violations,
                    )
        finally:
            await browser.close()


# --- Why `'unsafe-inline'` -------------------------------------------------------------------

_SCRIPT: Final = re.compile(r"<script(?![^>]*\bsrc=)([^>]*)>(.*?)</script>", re.DOTALL)


def _login_page_scripts(proxy: Proxy) -> list[tuple[str, str]]:
    """The inline scripts of a new login's first page: attributes and text."""
    with proxy.client() as client:
        start = client.get(f"{APP}/auth/login")
        page = client.get(start.headers["location"])
    assert page.status_code == 200, page.text
    return [(found[1], found[2]) for found in _SCRIPT.finditer(page.text)]


def test_no_hash_or_nonce_could_name_the_login_pages_scripts(proxy: Proxy) -> None:
    """Two logins get different inline scripts and none carries a nonce. If this fails
    after a Keycloak upgrade, `'unsafe-inline'` may no longer be needed."""
    first, second = _login_page_scripts(proxy), _login_page_scripts(proxy)

    assert len(first) == len(second) >= 3
    changed = [a for a, b in zip(first, second, strict=True) if a != b]
    assert any("startSessionPolling(" in text for _, text in changed), changed
    assert any("checkAuthSession(" in text for _, text in changed), changed
    assert not any("nonce" in attributes for attributes, _ in first)
