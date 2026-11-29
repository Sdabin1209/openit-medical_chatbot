"""The built web app served from the app's own origin (phase 6 design §4)."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from pydantic import SecretStr

from openit.interfaces.api.app import StartupRefused, create_api, create_app
from openit.interfaces.api.security_headers import CONTENT_SECURITY_POLICY
from openit.interfaces.settings import AppSettings
from tests.interfaces.api.conftest import ApiSetup, client_for
from tests.interfaces.api.test_create_app import PROMPTS_DIR, QUESTIONNAIRE_DIR, UNREACHED_IDP

INDEX = "<!doctype html><title>openit</title>"
SCREEN_PATHS = ["/", "/sessions/7", "/sessions/7/form", "/keys", "/login-error"]
IMMUTABLE = "public, max-age=31536000, immutable"

pytestmark = pytest.mark.asyncio


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    root = tmp_path / "dist"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text(INDEX)
    (root / "assets" / "app.js").write_text("console.log(1)")
    (tmp_path / "secret.txt").write_text("outside")
    return root


def _app(api: ApiSetup, web_dir: Path | None) -> FastAPI:
    return create_api(api.services(), web_dir=web_dir)


@pytest.mark.parametrize("path", SCREEN_PATHS)
async def test_each_screen_path_answers_the_index(api: ApiSetup, dist: Path, path: str) -> None:
    async with client_for(_app(api, dist)) as client:
        response = await client.get(path)

    assert response.status_code == 200
    assert response.text == INDEX
    assert response.headers["content-type"] == "text/html; charset=utf-8"
    assert response.headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert response.headers["cache-control"] == "no-store"


async def test_an_asset_is_cached_for_good(api: ApiSetup, dist: Path) -> None:
    async with client_for(_app(api, dist)) as client:
        response = await client.get("/assets/app.js")

    assert response.status_code == 200
    assert response.text == "console.log(1)"
    assert response.headers["content-type"] == "text/javascript; charset=utf-8"
    assert response.headers["cache-control"] == IMMUTABLE


async def test_a_missing_asset_is_a_problem_and_not_cached(api: ApiSetup, dist: Path) -> None:
    async with client_for(_app(api, dist)) as client:
        response = await client.get("/assets/nope.js")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/account/nope", "/api/v1/nope", "/sessions", "/sessions/7/x"])
async def test_other_paths_stay_404_problems(api: ApiSetup, dist: Path, path: str) -> None:
    async with client_for(_app(api, dist)) as client:
        response = await client.get(path)

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


async def test_without_a_web_dir_the_root_is_404(api: ApiSetup) -> None:
    async with client_for(_app(api, None)) as client:
        response = await client.get("/")

    assert response.status_code == 404
    assert response.headers["content-type"].startswith("application/problem+json")


@pytest.mark.parametrize(
    "path",
    [
        "/assets/../index.html",
        "/assets/%2e%2e/index.html",
        "/assets/%2e%2e/%2e%2e/secret.txt",
        "/assets/..%2findex.html",
        "/assets/%2e%2e%2f%2e%2e%2fsecret.txt",
    ],
)
async def test_nothing_outside_assets_is_served(api: ApiSetup, dist: Path, path: str) -> None:
    async with client_for(_app(api, dist)) as client:
        response = await client.get(path)

    assert INDEX not in response.text
    assert "outside" not in response.text
    assert response.headers.get("cache-control") != IMMUTABLE


def _settings(web_dir: Path) -> AppSettings:
    return AppSettings(
        _env_file=None,  # type: ignore[call-arg]
        database_url=SecretStr("postgresql+asyncpg://openit@127.0.0.1:1/openit"),
        questionnaire_dir=QUESTIONNAIRE_DIR,
        prompts_dir=PROMPTS_DIR,
        vllm_a_url="http://127.0.0.1:1/v1",
        vllm_b_url="http://127.0.0.1:1/v1",
        keycloak_public_url=UNREACHED_IDP,
        keycloak_internal_url=UNREACHED_IDP,
        web_client_secret=SecretStr("w"),
        backend_client_secret=SecretStr("b"),
        public_base_url="http://test",
        session_secret=SecretStr("s"),
        address_limits="on",
        web_dir=web_dir,
    )


async def test_a_web_dir_without_an_index_refuses_to_start(tmp_path: Path) -> None:
    with pytest.raises(StartupRefused, match=r"index\.html"):
        create_app(_settings(tmp_path))


async def test_create_app_serves_the_configured_web_dir(dist: Path) -> None:
    async with client_for(create_app(_settings(dist))) as client:
        response = await client.get("/keys")

    assert response.status_code == 200
    assert response.text == INDEX


async def test_web_dir_defaults_to_none() -> None:
    assert AppSettings.model_fields["web_dir"].default is None
