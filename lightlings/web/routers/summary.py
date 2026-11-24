from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter

from lightlings.core.db import session_scope
from lightlings.core.db.account import get_account
from lightlings.core.progress import (
    current_level,
    mark_seen,
    progress_by_kind,
    recent_feed,
)
from lightlings.core.sync import sync_problem
from lightlings.core.triumphs import current_title
from lightlings.web.schemas import SeenRequest, SeenResponse, SummaryView

router = APIRouter()


# Everything the Home page needs in one call
@router.get("/summary", response_model=SummaryView)
def summary() -> dict:
    account = get_account()
    with session_scope() as db:
        return {
            "level": asdict(current_level(db)),
            "recent": recent_feed(db),
            # Oldest first, so celebrations play back in the order things happened
            "unseen": list(reversed(recent_feed(db, limit=None, unseen_only=True))),
            "progress": progress_by_kind(db),
            "account_name": account.display_name if account else None,
            "last_synced_at": account.last_synced_at if account else None,
            "title": current_title(db),
            "history_mode": account.history_mode if account else None,
            "sync_problem": sync_problem(db),
        }


@router.post("/completions/seen", response_model=SeenResponse)
def completions_seen(body: SeenRequest) -> dict:
    with session_scope() as db:
        return {"marked": mark_seen(db, body.goal_ids)}
