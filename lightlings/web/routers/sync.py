from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query, Response, status

from lightlings.core.db import SyncRun, session_scope
from lightlings.core.integrations.bungie_client import BungieAuthError
from lightlings.core.sync import SyncDisabledError, SyncInProgressError
from lightlings.core.sync_worker import start_sync_now
from lightlings.web.schemas import SyncRunView, SyncStartView

router = APIRouter()


# "Sync now": answers at once with the run (202 if it just started), which the app polls
# until it isn't "running". A sync already in progress, or one that finished in the last
# minute, comes back instead of starting another.
@router.post("/sync", response_model=SyncStartView)
def sync_now(response: Response) -> dict:
    try:
        started = start_sync_now()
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

    if started.started:
        response.status_code = status.HTTP_202_ACCEPTED
    with session_scope() as db:
        run = db.get(SyncRun, started.run_id)
        return {"started": started.started, "run": SyncRunView.model_validate(run)}


@router.get("/sync/runs", response_model=list[SyncRunView])
def sync_runs(limit: int = Query(10, ge=1, le=100)) -> list[SyncRun]:
    with session_scope() as db:
        return db.query(SyncRun).order_by(SyncRun.id.desc()).limit(limit).all()


@router.get("/sync/runs/{run_id}", response_model=SyncRunView)
def sync_run(run_id: int) -> SyncRun:
    with session_scope() as db:
        run = db.get(SyncRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="No such sync")
    return run
