from __future__ import annotations

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, text

from lightlings.core.bungie_auth import DbTokenStore
from lightlings.core.config import load_config
from lightlings.core.db import Content, Goal, session_scope
from lightlings.core.db.shared import shared_session_scope
from lightlings.core.scheduler import next_sync_at

logger = logging.getLogger(__name__)

router = APIRouter()


class HealthComponent(BaseModel):
    ok: bool
    error: str | None = None
    details: dict[str, Any] | None = None


class HealthResponse(BaseModel):
    ok: bool
    # The app reads it on first launch: hosted means "sign in with Bungie"
    mode: Literal["selfhost", "hosted"]
    components: dict[str, HealthComponent]


def _check_database() -> HealthComponent:
    try:
        with session_scope() as db:
            content_count = db.query(func.count(Content.id)).scalar()
            goal_count = db.query(func.count(Goal.id)).scalar()
        return HealthComponent(
            ok=True, details={"content": content_count, "goals": goal_count}
        )
    except Exception:
        # Unauthenticated route: the detail goes to the log, not the response
        logger.exception("Database check failed during health check")
        return HealthComponent(ok=False, error="database error")


def _check_shared_database() -> HealthComponent:
    try:
        with shared_session_scope() as db:
            db.execute(text("SELECT 1"))
        return HealthComponent(ok=True)
    except Exception:
        logger.exception("Shared database check failed during health check")
        return HealthComponent(ok=False, error="database error")


def _check_bungie() -> HealthComponent:
    bungie = load_config().bungie
    if not bungie.configured:
        return HealthComponent(
            ok=False, error="LL_BUNGIE_API_KEY and LL_BUNGIE_CLIENT_ID are required"
        )

    if load_config().hosted:
        # Tokens are per user; health only says whether sign-in can work
        return HealthComponent(ok=True, details={"refresh_tokens": bool(bungie.client_secret)})

    tokens = DbTokenStore().load()
    details = {
        "refresh_tokens": bool(bungie.client_secret),
        "linked": tokens is not None,
        "token_usable": bool(tokens and (tokens.access_valid or tokens.refresh_valid)),
    }
    # Configured but unlinked/expired is still "ok" - the app works, sync just waits
    return HealthComponent(ok=True, details=details)


def _check_scheduler() -> HealthComponent:
    if load_config().hosted:
        from lightlings.core.hosted_sync import hosted_scheduler_running, in_flight

        return HealthComponent(ok=True, details={
            "enabled": hosted_scheduler_running(), "syncing_now": in_flight(),
        })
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
    if load_config().hosted:
        raise HTTPException(status_code=404)
    return RedirectResponse(url="/docs", status_code=307)


@router.get("/health", response_model=HealthResponse)
def health_check(response: Response) -> HealthResponse:
    hosted = load_config().hosted
    components = {
        "database": _check_shared_database() if hosted else _check_database(),
        "bungie": _check_bungie(),
        "scheduler": _check_scheduler(),
    }
    ok = all(c.ok for c in components.values())
    if hosted and not ok:
        # So Docker's healthcheck, deploy.sh's rollback and uptime monitors see it. Self-host
        # stays 200: the app reads `mode` from here even when the server is half set up.
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return HealthResponse(
        ok=ok,
        mode="hosted" if hosted else "selfhost",
        components=components,
    )
