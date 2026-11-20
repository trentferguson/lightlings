from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter
from pydantic import BaseModel, Field

from lightlings.core.celebrations import acknowledge, pending
from lightlings.core.db import session_scope
from lightlings.web.schemas import MAX_GOAL_IDS, CelebrationsView

router = APIRouter()


class CelebrationsAck(BaseModel):
    goal_ids: list[str] = Field(default=[], max_length=MAX_GOAL_IDS)
    level: int | None = None
    bond_levels: dict[str, int] = Field(default={}, max_length=100)
    bounty_ids: list[str] = Field(default=[], max_length=100)
    week_start: datetime | None = None
    seal_ids: list[str] = Field(default=[], max_length=100)


@router.get("/celebrations", response_model=CelebrationsView)
def get_celebrations() -> dict:
    with session_scope() as db:
        return pending(db)


@router.post("/celebrations/ack")
def ack_celebrations(body: CelebrationsAck) -> dict:
    # The app sends week_start back as UTC ("...Z"); stored datetimes are naive UTC
    week = body.week_start.replace(tzinfo=None) if body.week_start else None
    with session_scope() as db:
        acknowledge(
            db,
            goal_ids=body.goal_ids,
            level=body.level,
            bond_levels=body.bond_levels,
            bounty_ids=body.bounty_ids,
            week_start=week,
            seal_ids=body.seal_ids,
        )
    return {"ok": True}
