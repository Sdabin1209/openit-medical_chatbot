"""The API server's standard HTTP metrics (design 7a item 7): counted by route template,
never by a path value, so no session ID or patient text reaches a label."""

from pathlib import Path

import pytest

from openit.interfaces.api.app import create_api
from tests.interfaces.api.conftest import ApiSetup, client_for

pytestmark = pytest.mark.asyncio

SECRET_SEGMENT = "secret-patient-words-9f3a"


async def test_metrics_name_the_route_template_not_the_id(api: ApiSetup) -> None:
    session = await api.put()
    async with client_for(api.app()) as client:
        await client.get(f"/api/v1/sessions/{session.id}")
        metrics = await client.get("/metrics")
    assert metrics.status_code == 200
    assert 'handler="/api/v1/sessions/{session_id}"' in metrics.text
    assert str(session.id) not in metrics.text


async def test_unknown_paths_are_grouped(api: ApiSetup) -> None:
    async with client_for(api.app()) as client:
        await client.get(f"/no/such/{SECRET_SEGMENT}")
        metrics = await client.get("/metrics")
    assert SECRET_SEGMENT not in metrics.text
    assert 'handler="none"' in metrics.text


async def test_each_app_counts_on_its_own(api: ApiSetup) -> None:
    """Two apps in one process do not collide, and one does not see the other's counts."""
    first, second = api.app(), api.app()
    label = 'handler="/api/v1/sessions"'
    async with client_for(first) as client:
        await client.get("/api/v1/sessions")
        assert label in (await client.get("/metrics")).text
    async with client_for(second) as client:
        metrics = await client.get("/metrics")
    assert label not in metrics.text


async def test_metrics_are_not_in_the_api_schema(api: ApiSetup) -> None:
    app = api.app()
    assert "/metrics" not in app.openapi()["paths"]


async def test_static_files_are_counted_by_the_mount_not_the_file(
    api: ApiSetup, tmp_path: Path
) -> None:
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / f"{SECRET_SEGMENT}.js").write_text("x")
    (tmp_path / "index.html").write_text("<html></html>")
    app = create_api(api.services(), web_dir=tmp_path)
    async with client_for(app) as client:
        assert (await client.get(f"/assets/{SECRET_SEGMENT}.js")).status_code == 200
        metrics = await client.get("/metrics")
    assert SECRET_SEGMENT not in metrics.text
    assert 'handler="/assets"' in metrics.text


async def test_a_made_up_method_never_becomes_a_label(api: ApiSetup) -> None:
    async with client_for(api.app()) as client:
        for method in ("FOOBAR1", "FOOBAR2"):
            assert (await client.request(method, "/api/v1/sessions")).status_code >= 400
        await client.get("/api/v1/sessions")
        metrics = await client.get("/metrics")
    assert "FOOBAR" not in metrics.text
    assert 'method="OTHER"' in metrics.text
    assert 'method="GET"' in metrics.text


async def test_a_trailing_slash_never_becomes_a_label(api: ApiSetup, tmp_path: Path) -> None:
    """A path that matches only after a slash is added or removed is not redirected, so the
    instrumentator never sees the raw path."""
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html></html>")
    app = create_api(api.services(), web_dir=tmp_path)
    paths = (
        f"/api/v1/sessions/{SECRET_SEGMENT}/",
        f"/account/sessions/{SECRET_SEGMENT}/turns/",
        f"/sessions/{SECRET_SEGMENT}/",
        f"/sessions/{SECRET_SEGMENT}/form/",
        "/keys/",
    )
    async with client_for(app) as client:
        for path in paths:
            assert (await client.get(path)).status_code == 404, path
        metrics = await client.get("/metrics")
    assert SECRET_SEGMENT not in metrics.text
    assert 'handler="none"' in metrics.text
