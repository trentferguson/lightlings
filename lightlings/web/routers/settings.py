from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from lightlings.core.bond import set_player_zone, valid_timezone
from lightlings.core.db import session_scope
from lightlings.core.db.account import get_account
from lightlings.core.history import (
    HistoryModeError,
    history_mode,
    history_preview,
    set_history_mode,
)
from lightlings.web.schemas import AccountView, HistoryView

router = APIRouter()


class TimezoneRequest(BaseModel):
    # IANA name, e.g. "America/Chicago"
    timezone: str = Field(max_length=64)


# The app sends the phone's time zone on launch, for traits like "runs after 10pm".
# Overrides LL_TIMEZONE, which can't be right for everyone on a hosted server.
@router.put("/settings/timezone", status_code=204)
def put_timezone(body: TimezoneRequest) -> None:
    if not valid_timezone(body.timezone):
        raise HTTPException(status_code=422, detail=f"Unknown time zone: {body.timezone}")
    set_player_zone(body.timezone)


class HistoryRequest(BaseModel):
    mode: Literal["full", "fresh"]


def _history_view(preview: bool = True) -> dict:
    if not preview:
        return {"mode": history_mode(), "preview": None}
    with session_scope() as db:
        return {"mode": history_mode(), "preview": history_preview(db)}


# mode is null until the player picks one - the app's cue to show onboarding. It asks on
# every launch, so preview=false skips the two matcher dry runs.
@router.get("/settings/history", response_model=HistoryView)
def get_history(preview: bool = True) -> dict:
    return _history_view(preview)


@router.put("/settings/history", response_model=HistoryView)
def put_history(body: HistoryRequest) -> dict:
    try:
        set_history_mode(body.mode)
    except HistoryModeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _history_view()


# Bungie's BungieMembershipType values for Destiny platforms
PLATFORMS = {1: "Xbox", 2: "PlayStation", 3: "Steam", 5: "Stadia", 6: "Epic Games"}


# The Settings page's Account section
@router.get("/settings/account", response_model=AccountView)
def get_account_view() -> dict:
    account = get_account()
    if account is None:
        return {"display_name": None, "platform": None, "tracking_started_at": None}
    return {
        "display_name": account.display_name,
        "platform": PLATFORMS.get(account.membership_type),
        "tracking_started_at": account.tracking_started_at,
    }
