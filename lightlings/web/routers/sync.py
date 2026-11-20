from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException, Query

from lightlings.core.db import SyncRun, session_scope
from lightlings.core.integrations.bungie_client import BungieAPIError, BungieAuthError
from lightlings.core.progress import current_level
from lightlings.core.sync import SyncDisabledError, SyncInProgressError, run_sync
from lightlings.web.schemas import SyncResponse, SyncRunView

router = APIRouter()


# "Sync now" - blocks until done (a few seconds once the first sync is behind you)
@router.post("/sync", response_model=SyncResponse)
def sync_now() -> dict:
    try:
        result = run_sync()
    except SyncInProgressError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except SyncDisabledError as exc:
        raise HTTPException(
            status_code=409, detail={"code": "sync_disabled", "message": str(exc)}
        ) from None
    except BungieAuthError as exc:
        # Distinct code so the app can prompt for re-auth rather than show a generic error
        raise HTTPException(
            status_code=503, detail={"code": "bungie_reauth_required", "message": str(exc)}
        ) from None
    except BungieAPIError as exc:
        raise HTTPException(
            status_code=502, detail={"code": "bungie_error", "message": str(exc)}
        ) from None

    with session_scope() as db:
        level = current_level(db)
    return {
        "status": result.status,
        "first_sync": result.first_sync,
        "newly_completed": result.newly_completed,
        "records_newly_completed": result.records_newly_completed,
        "activities_added": result.activities_added,
        "pgcrs_fetched": result.pgcrs_fetched,
        "errors": result.errors,
        "level": asdict(level),
    }


@router.get("/sync/runs", response_model=list[SyncRunView])
def sync_runs(limit: int = Query(10, ge=1, le=100)) -> list[SyncRun]:
    with session_scope() as db:
        return db.query(SyncRun).order_by(SyncRun.id.desc()).limit(limit).all()
