from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func

from lightlings.core.bungie_auth import DbTokenStore
from lightlings.core.config import load_config
from lightlings.core.db import Content, Goal, session_scope
from lightlings.core.scheduler import next_sync_at

logger = logging.getLogger(__name__)

router = APIRouter()


class HealthComponent(BaseModel):
    ok: bool
    error: str | None = None
    details: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    ok: bool
    components: dict[str, HealthComponent]


def _check_database() -> HealthComponent:
    try:
        with session_scope() as db:
            content_count = db.query(func.count(Content.id)).scalar()
            goal_count = db.query(func.count(Goal.id)).scalar()
        return HealthComponent(
            ok=True, details={"content": content_count, "goals": goal_count}
        )
    except Exception as exc:
        logger.exception("Database check failed during health check")
        return HealthComponent(ok=False, error=str(exc))


def _check_bungie() -> HealthComponent:
    bungie = load_config().bungie
    if not bungie.configured:
        return HealthComponent(
            ok=False, error="LL_BUNGIE_API_KEY and LL_BUNGIE_CLIENT_ID are required"
        )

    tokens = DbTokenStore().load()
    details = {
        "refresh_tokens": bool(bungie.client_secret),
        "linked": tokens is not None,
        "token_usable": bool(tokens and (tokens.access_valid or tokens.refresh_valid)),
    }
    # Configured but unlinked/expired is still "ok" - the app works, sync just waits
    return HealthComponent(ok=True, details=details)


def _check_scheduler() -> HealthComponent:
    minutes = load_config().sync_interval_minutes
    next_run = next_sync_at()
    return HealthComponent(
        ok=True,
        details={
            "enabled": minutes > 0,
            "interval_minutes": minutes,
            "next_run": next_run.isoformat() if next_run else None,
        },
    )


# Redirect the root path to the interactive API docs
@router.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    return RedirectResponse(url="/docs", status_code=307)


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    components = {
        "database": _check_database(),
        "bungie": _check_bungie(),
        "scheduler": _check_scheduler(),
    }
    return HealthResponse(
        ok=all(c.ok for c in components.values()), components=components
    )
