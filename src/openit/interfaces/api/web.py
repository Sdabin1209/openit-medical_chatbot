"""Serve the built web app from the API's own origin (phase 6 design §4).

`/assets` is the build's hashed files; each screen path answers `index.html`, which the
app's router then takes over in the browser. Only the five screen paths do: there is no
catch-all, so an unknown path stays a 404 problem."""

from pathlib import Path
from typing import Final

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

INDEX_FILE: Final = "index.html"
_SCREEN_PATHS: Final = (
    "/",
    "/sessions/{session_id}",
    "/sessions/{session_id}/form",
    "/keys",
    "/login-error",
)


def mount_web(app: FastAPI, web_dir: Path) -> None:
    index = web_dir / INDEX_FILE

    async def serve_index() -> FileResponse:
        return FileResponse(index, media_type="text/html")

    for path in _SCREEN_PATHS:
        app.add_api_route(path, serve_index, methods=["GET"], include_in_schema=False)
    app.mount("/assets", StaticFiles(directory=web_dir / "assets"), name="web-assets")
