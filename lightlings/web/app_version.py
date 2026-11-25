from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

# Sent by the app on every request (app/src/lib/api.ts), from app.json's version
HEADER = "X-App-Version"


def parse_version(value: str) -> tuple[int, int, int] | None:
    # "1.2" == "1.2.0"
    parts = value.strip().split(".")
    if not 1 <= len(parts) <= 3 or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    major, minor, patch = (*map(int, parts), 0, 0)[:3]
    return major, minor, patch


def add_version_gate(app: FastAPI, minimum: str, update_url: str | None) -> None:
    floor = parse_version(minimum)
    if floor is None:
        raise ValueError(f"LL_MIN_APP_VERSION must look like 1.2.0, not '{minimum}'")

    @app.middleware("http")
    async def require_supported_app(request: Request, call_next):
        version = parse_version(request.headers.get(HEADER, ""))
        # No version: not the app (curl, uptime monitors, Bungie's sign-in redirect), and
        # an unreadable one isn't worth locking anyone out over
        if version is not None and version < floor:
            return JSONResponse(
                status_code=426,
                content={"detail": {
                    "code": "update_required",
                    "message": "This version of Lightlings is too old. Update to keep going.",
                    "update_url": update_url,
                }},
            )
        return await call_next(request)
