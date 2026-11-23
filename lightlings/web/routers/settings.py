from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from lightlings.core.bond import set_player_zone, valid_timezone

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
