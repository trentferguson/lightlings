from __future__ import annotations

# The demo control panel (/demo): buttons for the `--demo` CLI commands. Self-host only,
# and every route 404s unless the server is running on demo.sqlite, so it can't touch
# real data even if someone finds the URL.
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from lightlings.core.bond import bonds, max_bond_level
from lightlings.core.bounties import bounty_views
from lightlings.core.companion_state import current_state
from lightlings.core.companions import display_names, get_companions
from lightlings.core.db import (
    LOCAL_USER,
    Completion,
    Content,
    Expedition,
    Goal,
    ManualCheck,
    session_scope,
    utcnow,
)
from lightlings.core.db.account import get_account
from lightlings.core.demo import (
    SIM_KINDS,
    DemoError,
    grant_bond,
    is_demo_account,
    is_demo_database,
    return_expeditions,
    seed_demo,
    sim_activities,
    simulate_run,
)
from lightlings.core.expeditions import reopen_board, returns_at, tracked_run_times
from lightlings.core.history import history_mode
from lightlings.core.matcher import MatchResult, set_manual_check
from lightlings.core.ready import forget_ready
from lightlings.core.wishes import wish_view

PAGE = Path(__file__).resolve().parent.parent / "demo_panel.html"


def demo_only() -> None:
    if not is_demo_database():
        raise HTTPException(status_code=404, detail="Not Found")


router = APIRouter(prefix="/demo", dependencies=[Depends(demo_only)])
# The page itself holds no data, so it's served without the API token; the panel asks
# for one if the API calls come back 401
page_router = APIRouter(dependencies=[Depends(demo_only)])


@page_router.get("/demo", response_class=HTMLResponse, include_in_schema=False)
def demo_page() -> HTMLResponse:
    return HTMLResponse(PAGE.read_text(encoding="utf-8"))


def _fail(exc: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(exc))


def _changes(result: MatchResult) -> dict:
    return {"added": result.added, "removed": result.removed}


@router.get("/state")
def state() -> dict:
    kinds = list(SIM_KINDS)
    if not is_demo_account(get_account()):
        return {"seeded": False, "kinds": kinds}

    now = utcnow()
    with session_scope() as db:
        level, all_bonds, active = current_state(db)
        names = display_names()
        companions = [
            {
                "id": c.id,
                "name": names.get(c.id, c.name),
                "level": all_bonds[c.id].level,
                "prestige": all_bonds[c.id].prestige,
                "total_xp": all_bonds[c.id].total_xp,
                "max": all_bonds[c.id].xp_for_next_level is None,
                "unlocked": c.unlock_level <= level,
            }
            for c in get_companions()
        ]
        content_names = dict(db.query(Content.id, Content.name))
        run_times = tracked_run_times(db)
        expeditions = []
        for e in (db.query(Expedition).filter(Expedition.collected_at.is_(None))
                  .order_by(Expedition.sent_at)):
            back_at, _ = returns_at(e, run_times)
            expeditions.append({
                "destination": content_names.get(e.content_id, e.content_id),
                "companions": [names.get(cid, cid) for cid in e.companion_ids],
                # Relative, so the page needn't care that stored times are naive UTC
                "back_in_seconds": max(0, round((back_at - now).total_seconds())),
            })
        done = {c.goal_id: c for c in db.query(Completion)}
        manual = {goal_id for (goal_id,) in db.query(ManualCheck.goal_id)}
        goals = []
        for goal, content in (db.query(Goal, Content).join(Content, Goal.content_id == Content.id)
                              .order_by(Content.kind, Content.sort_order, Goal.sort_order)):
            completion = done.get(goal.id)
            goals.append({
                "id": goal.id,
                "name": f"{content.name} · {goal.variant.replace('_', ' ')}",
                "kind": content.kind,
                "xp": goal.xp,
                "status": (None if completion is None
                           else "implied" if completion.implied_by
                           else completion.source),
                "manual": goal.id in manual,
            })
        wish = wish_view(db, now)
        if wish["wish"]:
            wish["wish"] = {k: wish["wish"][k] for k in ("text", "progress", "count", "complete")}
        return {
            "seeded": True,
            "kinds": kinds,
            "activities": sim_activities(db),
            "level": level,
            "active": active and active["companion_id"],
            "history_mode": history_mode(),
            "max_bond_level": max_bond_level(),
            "companions": companions,
            "bounties": bounty_views(db, now)["bounties"],
            "wish": wish["wish"],
            "wishes_granted": wish["granted_today"],
            "wish_limit": wish["daily_limit"],
            "expeditions": expeditions,
            "goals": goals,
        }


@router.post("/seed")
def seed() -> dict:
    try:
        seed_demo()
    except DemoError as exc:
        raise _fail(exc) from exc
    # The file was wiped under the readiness cache; let the next request recheck it
    forget_ready(LOCAL_USER)
    return {"message": "Demo re-seeded: three weeks of history, Engram equipped."}


class SimulateRequest(BaseModel):
    kind: Literal[tuple(SIM_KINDS)]  # type: ignore[valid-type]
    activity: str | None = None
    fireteam: bool = False
    deaths: int = Field(default=0, ge=0, le=99)
    joined_midway: bool = False
    days_ago: float = Field(default=0, ge=0, le=365)
    time: int | None = Field(default=None, ge=30, le=6 * 3600)
    incomplete: bool = False


@router.post("/simulate")
def simulate(body: SimulateRequest) -> dict:
    try:
        result = simulate_run(
            body.kind,
            content_id=body.activity or None,
            solo=not body.fireteam,
            deaths=body.deaths,
            joined_midway=body.joined_midway,
            days_ago=body.days_ago,
            time_played=body.time,
            completed=not body.incomplete,
        )
    except DemoError as exc:
        raise _fail(exc) from exc
    award = result["bond_award"]
    return {
        "activity": result["activity"],
        "completions_added": result["completions_added"],
        "bond": award and {
            "xp": award.xp,
            "companion": award.companion_id,
            "base": award.base_xp,
            "modifiers": [[label, factor] for label, factor in award.modifiers],
        },
    }


@router.post("/return-expeditions")
def return_all() -> dict:
    try:
        count = return_expeditions()
    except DemoError as exc:
        raise _fail(exc) from exc
    return {"message": f"Brought {count} expedition{'' if count == 1 else 's'} home."}


@router.post("/reset-board")
def reset_board() -> dict:
    with session_scope() as db:
        count = reopen_board(db)
    return {"message": f"Reopened today's board and this week's raid ({count} reopened)."}


class GrantRequest(BaseModel):
    companion: str
    # None = exactly enough for max Bond this round
    xp: int | None = Field(default=None, ge=1, le=1_000_000)


@router.post("/grant-bond")
def grant(body: GrantRequest) -> dict:
    try:
        xp = grant_bond(body.companion, body.xp)
    except DemoError as exc:
        raise _fail(exc) from exc
    with session_scope() as db:
        info = bonds(db)[body.companion]
    name = display_names().get(body.companion, body.companion)
    return {"message": f"Gave {name} {xp} Bond - now Bond {info.level}."}


class CheckRequest(BaseModel):
    goal_id: str
    checked: bool = True


@router.post("/check")
def check(body: CheckRequest) -> dict:
    try:
        result = set_manual_check(body.goal_id, body.checked)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc.args[0])) from exc
    return _changes(result)
