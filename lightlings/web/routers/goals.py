from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from lightlings.core.db import session_scope
from lightlings.core.matcher import set_manual_check
from lightlings.core.progress import current_level
from lightlings.web.schemas import CheckResponse

router = APIRouter()


def _set_check(goal_id: str, checked: bool) -> dict:
    try:
        changes = set_manual_check(goal_id, checked)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown goal '{goal_id}'") from None

    with session_scope() as db:
        level = current_level(db)
    return {"changes": asdict(changes), "level": asdict(level)}


# Manually tick a goal (and everything it implies)
@router.post("/goals/{goal_id}/check", response_model=CheckResponse)
def check_goal(goal_id: str) -> dict:
    return _set_check(goal_id, True)


# Remove a manual tick - goals still proven by the API stay complete
@router.delete("/goals/{goal_id}/check", response_model=CheckResponse)
def uncheck_goal(goal_id: str) -> dict:
    return _set_check(goal_id, False)
