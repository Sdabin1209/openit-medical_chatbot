"""The browser harness: browsers in a container reach an app served on the host."""

import pytest
from fastapi import FastAPI, Request, Response
from playwright.async_api import async_playwright

from tests.support.browser import BROWSERS, connect, new_context, served

pytestmark = [pytest.mark.integration, pytest.mark.asyncio]


def _probe_app() -> FastAPI:
    app = FastAPI()

    @app.get("/set")
    def set_cookie(response: Response) -> str:
        response.set_cookie(
            "__Host-probe", "1", path="/", secure=True, httponly=True, samesite="lax"
        )
        return "set"

    @app.get("/read")
    def read(request: Request) -> Response:
        return Response(request.cookies.get("__Host-probe", "missing"), media_type="text/plain")

    return app


@pytest.mark.parametrize("name", BROWSERS)
async def test_browser_reaches_the_host_and_keeps_a_host_secure_cookie(
    name: str, browser_server: str
) -> None:
    with served(_probe_app()) as base:
        async with async_playwright() as playwright:
            browser = await connect(playwright, name, browser_server)
            try:
                page = await (await new_context(browser)).new_page()
                await page.goto(base + "/set")
                await page.goto(base + "/read")
                assert await page.inner_text("body") == "1"
            finally:
                await browser.close()
