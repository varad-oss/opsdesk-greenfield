"""Serves the built web app in the container image, where there is no Vite server."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse

from opsdesk.core.errors import not_found


def mount_web(app: FastAPI, dist: Path) -> None:
    """Static files plus index.html for client-side routes. Does nothing when the web app is not built."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        return

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise not_found("endpoint")
        target = (root / path).resolve()
        if target.is_file() and target.is_relative_to(root):
            return FileResponse(target)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
