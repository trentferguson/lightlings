from __future__ import annotations

import logging
import random
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from pydantic import BaseModel, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .catalog import get_content_dir
from .db import ActivityRun, BountyClaim, Content, Goal, utcnow

logger = logging.getLogger(__name__)

# Destiny's weekly reset: Tuesday 17:00 UTC
RESET_WEEKDAY = 1  # Monday = 0
RESET_HOUR = 17


class CatalogFilter(BaseModel):
    kind: str
    variant: str | None = None


class BountyMatch(BaseModel):
    modes: list[int] = []
    catalog: list[CatalogFilter] = []

    @model_validator(mode="after")
    def _not_empty(self) -> BountyMatch:
        if not self.modes and not self.catalog:
            raise ValueError(
                "match needs modes and/or catalog - an empty match would count every run"
            )
        return self


class BountyDef(BaseModel):
    id: str
    name: str
    description: str
    count: int
    bond_xp: int
    deathless: bool = False
    match: BountyMatch


class BountyPool(BaseModel):
    weekly_count: int
    bounties: list[BountyDef]


_pool: BountyPool | None = None


def get_bounties_path() -> Path:
    return get_content_dir() / "bounties" / "bounties.yaml"


def load_bounties(path: Path | None = None) -> BountyPool | None:
    global _pool
    path = path or get_bounties_path()
    if not path.exists():
        logger.warning("No bounty pool at %s - bounties disabled", path)
        _pool = None
        return None
    _pool = BountyPool.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    ids = [b.id for b in _pool.bounties]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate bounty ids")
    logger.info("Bounty pool loaded: %d bounties, %d per week", len(ids), _pool.weekly_count)
    return _pool


def get_pool() -> BountyPool | None:
    return _pool


def week_start(now: datetime | None = None) -> datetime:
    # Most recent Tuesday 17:00 UTC at or before `now` (naive UTC, like the DB)
    now = now or utcnow()
    days_back = (now.weekday() - RESET_WEEKDAY) % 7
    start = (now - timedelta(days=days_back)).replace(
        hour=RESET_HOUR, minute=0, second=0, microsecond=0
    )
    if start > now:
        start -= timedelta(days=7)
    return start


def weekly_bounties(start: datetime, pool: BountyPool | None = None) -> list[BountyDef]:
    # Seeded by the week, so the "random" draw is the same every time - no need to
    # store which bounties were picked
    pool = pool or _pool
    if pool is None:
        return []
    ordered = sorted(pool.bounties, key=lambda b: b.id)
    rng = random.Random(start.isoformat())
    return rng.sample(ordered, k=min(pool.weekly_count, len(ordered)))


def catalog_hashes(db: Session, filters: list[CatalogFilter]) -> set[int]:
    # Activity hashes of catalog goals matching any filter (shared with Bond rules)
    hashes: set[int] = set()
    for f in filters:
        query = (
            db.query(Goal.activity_hashes)
            .join(Content, Goal.content_id == Content.id)
            .filter(Content.kind == f.kind, Goal.verify_method == "activity")
        )
        if f.variant:
            query = query.filter(Goal.variant == f.variant)
        hashes.update(h for (hs,) in query for h in hs or [])
    return hashes


def bounty_progress(db: Session, bounty: BountyDef, start: datetime) -> int:
    end = start + timedelta(days=7)
    conditions = []
    if bounty.match.modes:
        conditions.append(ActivityRun.mode.in_(bounty.match.modes))
    hashes = catalog_hashes(db, bounty.match.catalog)
    if hashes:
        conditions.append(ActivityRun.activity_hash.in_(hashes))
    if not conditions:
        return 0

    query = db.query(ActivityRun.instance_id).filter(
        ActivityRun.completed.is_(True),
        ActivityRun.period >= start,
        ActivityRun.period < end,
        or_(*conditions),
    )
    if bounty.deathless:
        query = query.filter(ActivityRun.deaths == 0)
    # Distinct: one run listed under two characters still counts once
    return len({instance_id for (instance_id,) in query})


def bounty_views(db: Session, now: datetime | None = None) -> dict:
    start = week_start(now)
    claimed = {
        b for (b,) in db.query(BountyClaim.bounty_id).filter(BountyClaim.week_start == start)
    }
    views = []
    for bounty in weekly_bounties(start):
        progress = bounty_progress(db, bounty, start)
        views.append({
            "id": bounty.id,
            "name": bounty.name,
            "description": bounty.description,
            "count": bounty.count,
            "progress": min(progress, bounty.count),
            "bond_xp": bounty.bond_xp,
            "complete": progress >= bounty.count,
            "claimed": bounty.id in claimed,
        })
    return {"week_start": start, "week_end": start + timedelta(days=7), "bounties": views}


class BountyClaimError(Exception):
    pass


def claim_bounty(
    db: Session, bounty_id: str, companion_id: str, now: datetime | None = None
) -> BountyClaim:
    start = week_start(now)
    bounty = next((b for b in weekly_bounties(start) if b.id == bounty_id), None)
    if bounty is None:
        raise BountyClaimError(f"'{bounty_id}' isn't one of this week's bounties")
    if db.query(BountyClaim).filter_by(bounty_id=bounty_id, week_start=start).first():
        raise BountyClaimError("Already claimed this week")
    if bounty_progress(db, bounty, start) < bounty.count:
        raise BountyClaimError("Bounty isn't complete yet")

    claim = BountyClaim(
        bounty_id=bounty_id,
        week_start=start,
        companion_id=companion_id,
        bond_xp=bounty.bond_xp,
        claimed_at=now or utcnow(),
    )
    db.add(claim)
    db.flush()
    return claim
