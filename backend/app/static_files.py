"""Serving the built frontend from the API process: one container for both.

The frontend is a single-page app: any path that is neither an API route nor
a file of the build gets index.html, and the app routes from there.
"""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.settings import settings

# Hashed file names: safe to cache for good.
_IMMUTABLE_PREFIX = "_app/immutable/"
# Must always be fetched again, or an installed app never updates.
_NEVER_CACHED = {"index.html", "service-worker.js", "manifest.webmanifest"}


def _resolve(root: Path, path: str) -> Path | None:
    """The file `path` names inside `root`, or None (missing, or outside)."""
    candidate = (root / path).resolve()
    if candidate != root and root not in candidate.parents:
        return None
    return candidate if candidate.is_file() else None


def mount_frontend(app: FastAPI) -> None:
    root = settings.static_dir.resolve()
    index = root / "index.html"
    if not index.is_file():
        # API only (development: the frontend runs on its own dev server).
        return

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404)
        found = _resolve(root, path) if path else None
        if found is None:
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
        if path.startswith(_IMMUTABLE_PREFIX):
            cache = "public, max-age=31536000, immutable"
        elif path in _NEVER_CACHED:
            cache = "no-cache"
        else:
            cache = "public, max-age=3600"
        return FileResponse(found, headers={"Cache-Control": cache})
