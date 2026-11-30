"""The web app's mock mode (`npm run dev:mock`) in a real browser.

The Vite dev server runs on the test host's loopback, as a front-end developer runs it; Chromium
in the Playwright container reaches it through `expose_network` (tests/support/browser.py). The
fake API is MSW's service worker, so this is the one test that runs it: page loads passing
through it, the login link, a reload, a streamed reply, the logout, and a route it does not
answer.
"""

import os
import shutil
import signal
import subprocess
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import IO, Final

import httpx
import pytest
from playwright.async_api import ConsoleMessage, Page, async_playwright, expect

from tests.support.browser import connect, free_port

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]

WEB: Final = Path(__file__).resolve().parents[2] / "web"
TIMEOUT_MS: Final = 30_000
ANSWER: Final = "네, 괜찮아요"

# Every text the counselor's last bubble showed, recorded in the page: a poll from here could
# miss the steps of a stream that is 30 ms a character.
_WATCH: Final = """() => {
  window.__seen = [];
  const last = () => {
    const all = document.querySelectorAll(".bubble--counselor");
    return all.length === 0 ? "" : all[all.length - 1].textContent;
  };
  const log = document.querySelector(".chat-log");
  new MutationObserver(() => window.__seen.push(last()))
    .observe(log, { subtree: true, childList: true, characterData: true });
}"""


@pytest.fixture(scope="module")
def mock_site() -> Iterator[str]:
    """`npm run dev:mock` on a free loopback port; its base URL as the browser reaches it."""
    npm = shutil.which("npm")
    if npm is None or not (WEB / "node_modules").is_dir():
        pytest.skip("npm and web/node_modules are needed to run the mock mode")
    port = free_port()
    vite = ["--host", "127.0.0.1", "--port", str(port), "--strictPort"]
    # A file, not a pipe: nobody reads a pipe while the server runs, and a full one would stop it.
    with tempfile.TemporaryFile() as output:
        server = subprocess.Popen(
            [npm, "--prefix", str(WEB), "run", "dev:mock", "--", *vite],
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _wait_for(server, output, f"http://127.0.0.1:{port}/")
            # localhost, as the developer opens it: a secure context, so the service worker runs.
            yield f"http://localhost:{port}"
        finally:
            # npm, its shell and Vite share the new session's process group.
            os.killpg(server.pid, signal.SIGTERM)
            try:
                server.wait(timeout=15)
            except subprocess.TimeoutExpired:
                os.killpg(server.pid, signal.SIGKILL)
                server.wait()


def _wait_for(server: subprocess.Popen[bytes], output: IO[bytes], url: str) -> None:
    """Until the dev server answers `url`; its output in the error if it stops or is too slow."""
    deadline = time.monotonic() + 60
    while True:
        if server.poll() is not None or time.monotonic() > deadline:
            output.seek(0)
            raise RuntimeError(f"dev:mock did not start: {output.read().decode()}")
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.2)


async def _choose(page: Page, label: str) -> None:
    """Pick a situation in the mock mode's picker; the page reloads."""
    picker = page.get_by_role("complementary", name="가짜 API 상황")
    await picker.locator("summary").click()
    await picker.get_by_role("combobox", name="상황").select_option(label=label)
    async with page.expect_navigation():
        await picker.get_by_role("button", name="바꾸기").click()


async def test_the_mock_mode_runs_every_step_in_chromium(
    browser_server: str, mock_site: str
) -> None:
    async with async_playwright() as playwright:
        browser = await connect(playwright, "chromium", browser_server)
        try:
            page = await (await browser.new_context()).new_page()
            page.set_default_timeout(TIMEOUT_MS)
            errors: list[str] = []
            console: list[str] = []
            page.on("pageerror", lambda error: errors.append(str(error)))

            def heard(message: ConsoleMessage) -> None:
                if message.type == "error":
                    console.append(message.text)

            page.on("console", heard)

            # The welcome page: the default situation is "로그인 전".
            await page.goto(mock_site + "/")
            login = page.get_by_role("link", name="로그인")
            await expect(login).to_be_visible()
            picker = page.get_by_role("complementary", name="가짜 API 상황")
            await expect(picker.locator("summary")).to_contain_text("로그인 전")

            # The login link comes back to the app, logged in, with the mark gone from the address.
            await login.click()
            await expect(page.get_by_role("heading", name="문진 목록")).to_be_visible()
            await expect(page.get_by_role("link", name="이어 하기", exact=False)).to_be_visible()
            assert page.url == mock_site + "/"

            # A situation chosen stays through a reload.
            await _choose(page, "진행 중 문진")
            await expect(picker.locator("summary")).to_contain_text("진행 중 문진")
            await page.reload()
            await expect(picker.locator("summary")).to_contain_text("진행 중 문진")
            await expect(page.get_by_role("heading", name="문진 목록")).to_be_visible()

            # A message: the reply grows in steps, then the form is read again.
            await page.get_by_role("link", name="이어 하기", exact=False).click()
            region = page.get_by_role("region", name="대화 내용")
            await expect(region).to_be_visible()
            progress = page.get_by_role("progressbar", name="문진 진행").first
            before = await progress.get_attribute("aria-valuetext")
            counselor = region.locator(".bubble--counselor")
            replies = await counselor.count()
            await page.evaluate(_WATCH)
            await page.get_by_role("textbox", name="보낼 말").fill(ANSWER)
            await page.keyboard.press("Enter")
            await expect(counselor).to_have_count(replies + 1)
            await expect(page.locator(".typing")).to_have_count(0)
            await expect(region.locator(".bubble--patient").last).to_contain_text(ANSWER)
            await expect(progress).not_to_have_attribute("aria-valuetext", before or "")
            reply = (await counselor.last.text_content() or "").removeprefix("상담원: ")
            await expect(page.get_by_role("textbox", name="보낼 말")).to_be_enabled()
            seen: list[str] = await page.evaluate("window.__seen")
            parts = {
                text.removeprefix("상담원: ")
                for text in seen
                if text.removeprefix("상담원: ") != reply
                and reply.startswith(text.removeprefix("상담원: "))
                and text.removeprefix("상담원: ") != ""
            }
            assert len(parts) >= 2, f"the reply came in {len(parts)} visible steps: {sorted(parts)}"

            # Logout lands on the welcome page.
            async with page.expect_navigation():
                await page.get_by_role("button", name="로그아웃").click()
            await expect(page.get_by_role("link", name="로그인")).to_be_visible()
            assert page.url == mock_site + "/"

            assert errors == []
            unhandled = [text for text in console if "[MSW]" in text or "request handler" in text]
            assert unhandled == [], unhandled
            # A refused request the screens expect (401 on the welcome page) is the only other kind.
            others = [text for text in console if "status of 401" not in text]
            assert others == [], others

            # And a route the fake API does not answer is an error in the console, not a quiet
            # index.html from the dev server. In the browser MSW's "error" strategy answers 500
            # with its own message (under Node the request rejects).
            async with page.expect_console_message(
                lambda message: message.type == "error" and "/account/nope" in message.text
            ):
                status, body = await page.evaluate(
                    "fetch('/account/nope').then(async (r) => [r.status, await r.text()])"
                )
            assert status == 500
            assert "[MSW]" in body
        finally:
            await browser.close()
