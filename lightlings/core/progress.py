from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import or_
from sqlalchemy.orm import Session

from .db import Completion, Content, Goal, ManualCheck, utcnow
from .progression import LevelInfo, level_for_xp

RECENT_FEED_LIMIT = 20


def total_xp(db: Session) -> int:
    # XP is never stored - always the sum over completed goals
    return sum(
        xp for (xp,) in db.query(Goal.xp).join(Completion, Completion.goal_id == Goal.id)
    )


def current_level(db: Session) -> LevelInfo:
    return level_for_xp(total_xp(db))


def _goal_view(goal: Goal, completion: Completion | None, manual: bool) -> dict[str, Any]:
    return {
        "id": goal.id,
        "variant": goal.variant,
        "xp": goal.xp,
        "verify_method": goal.verify_method,
        "completed": completion is not None,
        "source": completion.source if completion else None,
        "implied_by": completion.implied_by if completion else None,
        "completed_at": completion.completed_at if completion else None,
        "before_tracking": completion.before_tracking if completion else False,
        # Lets the app show "undo" only on goals the user actually ticked
        "manually_checked": manual,
    }


def _content_view(
    content: Content, completions: dict[str, Completion], manual: set[str]
) -> dict[str, Any]:
    goals = [_goal_view(g, completions.get(g.id), g.id in manual) for g in content.goals]
    children = [_content_view(c, completions, manual) for c in content.children]
    # Totals roll up children, so a campaign's counts cover all its missions
    return {
        "id": content.id,
        "kind": content.kind,
        "name": content.name,
        "expansion": content.expansion,
        "location": content.location,
        "available": content.available,
        "goals": goals,
        "children": children,
        "completed_goals": sum(g["completed"] for g in goals)
        + sum(c["completed_goals"] for c in children),
        "total_goals": len(goals) + sum(c["total_goals"] for c in children),
        "xp_earned": sum(g["xp"] for g in goals if g["completed"])
        + sum(c["xp_earned"] for c in children),
        "xp_total": sum(g["xp"] for g in goals) + sum(c["xp_total"] for c in children),
    }


def _completion_state(db: Session) -> tuple[dict[str, Completion], set[str]]:
    completions = {c.goal_id: c for c in db.query(Completion).all()}
    manual = {goal_id for (goal_id,) in db.query(ManualCheck.goal_id)}
    return completions, manual


def list_content(db: Session, kind: str | None = None) -> list[dict[str, Any]]:
    query = db.query(Content)
    if kind:
        query = query.filter(Content.kind == kind)
    completions, manual = _completion_state(db)
    return [
        _content_view(c, completions, manual)
        for c in query.order_by(Content.kind, Content.sort_order)
    ]


def get_content(db: Session, content_id: str) -> dict[str, Any] | None:
    content = db.get(Content, content_id)
    if content is None:
        return None
    completions, manual = _completion_state(db)
    return _content_view(content, completions, manual)


def recent_feed(
    db: Session, limit: int | None = RECENT_FEED_LIMIT, unseen_only: bool = False
) -> list[dict[str, Any]]:
    # One item per thing you actually did - implied rungs ride along with the completion
    # that caused them. unseen_only: just the ones the app hasn't celebrated yet.
    rows = (
        db.query(Completion, Goal, Content)
        .join(Goal, Completion.goal_id == Goal.id)
        .join(Content, Goal.content_id == Content.id)
        .all()
    )

    implied_by: dict[str, list[tuple[Completion, Goal]]] = {}
    for completion, goal, _content in rows:
        if completion.implied_by:
            implied_by.setdefault(completion.implied_by, []).append((completion, goal))

    feed = []
    for completion, goal, content in rows:
        if completion.implied_by or completion.before_tracking or completion.completed_at is None:
            continue
        if unseen_only and (completion.seen_at is not None or completion.source != "verified"):
            continue
        children = implied_by.get(goal.id, [])
        feed.append({
            "goal_id": goal.id,
            "content_id": content.id,
            "content_name": content.name,
            "kind": content.kind,
            "parent_name": content.parent.name if content.parent else None,
            "variant": goal.variant,
            "completed_at": completion.completed_at,
            "source": completion.source,
            "xp": goal.xp + sum(g.xp for _c, g in children),
            "implied": sorted(g.id for _c, g in children),
        })

    feed.sort(key=lambda item: item["completed_at"] or datetime.min, reverse=True)
    return feed[:limit] if limit else feed


def mark_seen(db: Session, goal_ids: list[str]) -> int:
    # Acknowledges completions (plus the rungs they implied) after the app celebrates.
    # Takes explicit ids instead of "mark everything", so a completion that arrives
    # between fetching and acknowledging isn't swallowed.
    now = utcnow()
    marked = 0
    for completion in db.query(Completion).filter(
        or_(Completion.goal_id.in_(goal_ids), Completion.implied_by.in_(goal_ids)),
        Completion.seen_at.is_(None),
    ):
        completion.seen_at = now
        marked += 1
    return marked


def progress_by_kind(db: Session) -> list[dict[str, Any]]:
    completed = {goal_id for (goal_id,) in db.query(Completion.goal_id)}
    totals: dict[str, dict[str, int]] = {}
    for goal_id, kind in db.query(Goal.id, Content.kind).join(Content):
        entry = totals.setdefault(kind, {"completed": 0, "total": 0})
        entry["total"] += 1
        entry["completed"] += goal_id in completed
    return [{"kind": kind, **counts} for kind, counts in sorted(totals.items())]
