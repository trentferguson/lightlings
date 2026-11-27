from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from lightlings.core.bond import bonds
from lightlings.core.celebrations import settle_report_bond_ups
from lightlings.core.db import session_scope, utcnow
from lightlings.core.expeditions import (
    ExpeditionError,
    collect,
    expedition_view,
    expeditions_view,
    friendship_ups,
    preview,
    preview_breakdown,
    preview_friends,
    preview_trinkets,
    send,
    shared_trips,
    tracked_run_times,
)
from lightlings.web.schemas import (
    ExpeditionCollectResponse,
    ExpeditionFireteam,
    ExpeditionPreview,
    ExpeditionsView,
    ExpeditionView,
)

router = APIRouter()


# Today's board, plus expeditions that are out or back and waiting
@router.get("/expeditions", response_model=ExpeditionsView)
def get_expeditions() -> dict:
    with session_scope() as db:
        return expeditions_view(db)


# The success chance a fireteam would have, without sending it. A fireteam that
# can't go isn't an error here - the app shows `problem` while you're picking.
@router.post("/expeditions/{slot}/preview", response_model=ExpeditionPreview)
def preview_fireteam(slot: int, fireteam: ExpeditionFireteam) -> dict:
    with session_scope() as db:
        try:
            chance = preview(db, slot, fireteam.companion_ids)
        except ExpeditionError as exc:
            return {"chance": None, "problem": str(exc), "friends": []}
        return {"chance": chance, "problem": None,
                "breakdown": preview_breakdown(db, slot, fireteam.companion_ids),
                "friends": preview_friends(db, fireteam.companion_ids),
                **preview_trinkets(db, slot, fireteam.companion_ids)}


@router.post("/expeditions/{slot}/send", response_model=ExpeditionView)
def send_fireteam(slot: int, fireteam: ExpeditionFireteam) -> dict:
    now = utcnow()
    with session_scope() as db:
        try:
            expedition = send(db, slot, fireteam.companion_ids, now)
        except ExpeditionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        return expedition_view(db, expedition, tracked_run_times(db), now)


@router.post("/expeditions/{expedition_id}/collect", response_model=ExpeditionCollectResponse)
def collect_report(expedition_id: int) -> dict:
    now = utcnow()
    with session_scope() as db:
        before = bonds(db)
        trips_before = shared_trips(db)
        try:
            expedition = collect(db, expedition_id, now)
        except ExpeditionError as exc:
            status = 404 if "No such" in str(exc) else 409
            raise HTTPException(status_code=status, detail=str(exc)) from None
        after = bonds(db)
        trips_after = shared_trips(db)
        view = expedition_view(db, expedition, tracked_run_times(db), now)
        ids = expedition.companion_ids
        result = {
            "expedition": view,
            "bond_before": {cid: asdict(before[cid]) for cid in ids if cid in before},
            "bond_after": {cid: asdict(after[cid]) for cid in ids if cid in after},
            "friendship_ups": friendship_ups(ids, trips_before, trips_after),
        }
    # Once the collect is committed: the seen markers are written in a session of their own
    with session_scope() as db:
        result["bond_ups"] = settle_report_bond_ups(db, ids, before)
    return result
