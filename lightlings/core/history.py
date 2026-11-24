from __future__ import annotations

# Import my history or start fresh (docs/hosting-plan.md "Fresh start mode"). One account
# setting that changes what the matcher counts; everything else is derived from that.
from sqlalchemy.orm import Session

from .bond import record_equip
from .celebrations import settle_after_history_change
from .companion_state import current_state
from .companions import get_companions
from .db import BungieAccount, Goal, session_scope
from .db.account import ACCOUNT_ID
from .habitats import get_habitats
from .matcher import HISTORY_MODES, MatchResult, desired_completions, run_matcher
from .progression import level_for_xp


class HistoryModeError(Exception):
    pass


def history_mode() -> str | None:
    with session_scope() as db:
        account = db.get(BungieAccount, ACCOUNT_ID)
        return account.history_mode if account else None


def history_preview(db: Session) -> dict[str, dict]:
    # Where each choice would start you, for the "import or start fresh" screen. A dry run
    # of the matcher: nothing is written.
    xp = dict(db.query(Goal.id, Goal.xp).all())
    preview = {}
    for mode in HISTORY_MODES:
        desired = desired_completions(db, mode)
        level = level_for_xp(sum(xp.get(goal_id, 0) for goal_id in desired)).level
        preview[mode] = {
            "level": level,
            "completions": len(desired),
            "companions": sum(1 for c in get_companions() if level >= c.unlock_level),
            "habitats": sum(1 for h in get_habitats() if level >= h.unlock_level),
        }
    return preview


def set_history_mode(mode: str) -> MatchResult:
    # Either way works any time. Fresh -> full imports the history (old completions arrive
    # already seen, so it's one level-up, not hundreds of celebrations); full -> fresh
    # re-locks things, so the app confirms first.
    if mode not in HISTORY_MODES:
        raise HistoryModeError(f"Unknown history mode '{mode}' (use {' or '.join(HISTORY_MODES)})")
    with session_scope() as db:
        account = db.get(BungieAccount, ACCOUNT_ID)
        if account is None:
            raise HistoryModeError("No Bungie account linked")
        account.history_mode = mode

    result = run_matcher()
    with session_scope() as db:
        settle_after_history_change(db)
        # A lower level can lock the equipped companion; the app falls back to the first
        # unlocked one, and Bond has to follow it
        _, _, active = current_state(db)
        if active:
            record_equip(db, active["companion_id"])
    return result
