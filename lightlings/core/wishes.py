from __future__ import annotations

import logging
import random
import re
from datetime import datetime, timedelta
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .bounties import RESET_HOUR, BountyMatch, catalog_hashes
from .catalog import get_content_dir
from .db import ActivityRun, WishClaim, utcnow

logger = logging.getLogger(__name__)

# Bond the demo hands out without playing (`--demo grant-bond`) is stored as a
# granted wish with this id. It counts toward Bond, but not as a real wish.
GIFT_WISH_ID = "demo-gift"

# Wishes: the companion always wants one small thing. Grant it (play the run, claim
# the Bond) and it wishes for something new, up to the pool's `daily_limit` (the app
# draws the day as a constellation with that many stars). The chain starts over at
# Destiny's daily reset.
#
# Only grants are stored: wish N of a day is a seeded pick (day + N), "made" when
# wish N-1 was granted (or at the reset). Only runs that finish after a wish was
# made count toward it, so one long session can't fulfil a whole chain.


_HIGHLIGHT = re.compile(r"\[([^\[\]]*)\]")


def parse_wish_text(raw: str) -> tuple[str | None, list[dict]]:
    # Wish text markup: an optional lead-in before `|`, and [brackets] around the words
    # the wish card highlights, e.g.
    #   "I wish we could | run a [Solo Op] together."
    # -> lead "I wish we could", parts [run a ][Solo Op][ together.]
    lead, sep, body = raw.partition("|")
    if sep:
        lead, body = lead.strip() or None, body.strip()
        if "|" in body:
            raise ValueError(f"wish text has more than one '|': {raw!r}")
    else:
        lead, body = None, raw.strip()
    # split() with a group alternates plain text and bracketed text
    parts = [
        {"text": chunk, "highlight": i % 2 == 1}
        for i, chunk in enumerate(_HIGHLIGHT.split(body))
        if chunk
    ]
    if any("[" in p["text"] or "]" in p["text"] for p in parts):
        raise ValueError(f"wish text has an unmatched bracket: {raw!r}")
    if not parts:
        raise ValueError(f"wish text has nothing after the lead-in: {raw!r}")
    return lead, parts


def plain_wish_text(lead: str | None, parts: list[dict]) -> str:
    # The whole line without markup - what the companion says in its bubble
    body = "".join(p["text"] for p in parts)
    return f"{lead} {body}" if lead else body


class WishDef(BaseModel):
    id: str
    # In the companion's voice. May carry markup (see parse_wish_text); the API sends it
    # both plain and split.
    text: str
    count: int = 1
    bond_xp: int
    deathless: bool = False
    match: BountyMatch

    @field_validator("text")
    @classmethod
    def _check_markup(cls, text: str) -> str:
        parse_wish_text(text)
        return text


class WishPool(BaseModel):
    # Wishes per day; after the last one the companion is content until the reset
    daily_limit: int = Field(default=7, ge=1)
    wishes: list[WishDef]


_pool: WishPool | None = None


def get_wishes_path() -> Path:
    return get_content_dir() / "wishes" / "wishes.yaml"


def load_wishes(path: Path | None = None) -> WishPool | None:
    global _pool
    path = path or get_wishes_path()
    if not path.exists():
        logger.warning("No wish pool at %s - wishes disabled", path)
        _pool = None
        return None
    _pool = WishPool.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    ids = [w.id for w in _pool.wishes]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate wish ids")
    if not ids:
        raise ValueError(f"{path.name}: needs at least one wish")
    logger.info("Wish pool loaded: %d wishes", len(ids))
    return _pool


def get_wish_pool() -> WishPool | None:
    return _pool


def day_start(now: datetime | None = None) -> datetime:
    # Most recent daily reset (17:00 UTC) at or before `now` (naive UTC, like the DB)
    now = now or utcnow()
    start = now.replace(hour=RESET_HOUR, minute=0, second=0, microsecond=0)
    if start > now:
        start -= timedelta(days=1)
    return start


def pick_wish(start: datetime, index: int, previous_id: str | None,
              pool: WishPool | None = None) -> WishDef | None:
    # Seeded by the day and the wish's place in the chain, so it's stable however often
    # it's computed. Never the same wish twice in a row.
    pool = pool or _pool
    if pool is None:
        return None
    options = sorted(pool.wishes, key=lambda w: w.id)
    if previous_id and len(options) > 1:
        options = [w for w in options if w.id != previous_id]
    return random.Random(f"{start.isoformat()}#{index}").choice(options)


def _run_end(run: ActivityRun) -> datetime:
    # Bungie's `period` is when the activity started; add the time played to get
    # (roughly) when it finished
    return run.period + timedelta(seconds=run.time_played_seconds or 0)


def wish_progress(db: Session, wish: WishDef, made_at: datetime, until: datetime) -> int:
    conditions = []
    if wish.match.modes:
        conditions.append(ActivityRun.mode.in_(wish.match.modes))
    hashes = catalog_hashes(db, wish.match.catalog)
    if hashes:
        conditions.append(ActivityRun.activity_hash.in_(hashes))
    if not conditions:
        return 0

    query = db.query(ActivityRun).filter(
        ActivityRun.completed.is_(True),
        ActivityRun.period < until,
        # Cheap pre-filter: nothing that started a day before the wish can count
        ActivityRun.period >= made_at - timedelta(days=1),
        or_(*conditions),
    )
    if wish.deathless:
        query = query.filter(ActivityRun.deaths == 0)
    # Distinct: one run listed under two characters still counts once
    return len({run.instance_id for run in query if _run_end(run) >= made_at})


def _todays_claims(db: Session, start: datetime) -> list[WishClaim]:
    return (
        db.query(WishClaim)
        .filter(WishClaim.day_start == start)
        .order_by(WishClaim.index)
        .all()
    )


def _current(db: Session, now: datetime) -> tuple[datetime, int, WishDef | None, datetime]:
    start = day_start(now)
    claims = _todays_claims(db, start)
    index = len(claims)
    previous = claims[-1] if claims else None
    # Past the daily limit there's no current wish until the reset
    done = _pool is not None and index >= _pool.daily_limit
    wish = None if done else pick_wish(start, index, previous.wish_id if previous else None)
    made_at = previous.claimed_at if previous else start
    return start, index, wish, made_at


def wish_view(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    start, index, wish, made_at = _current(db, now)
    end = start + timedelta(days=1)
    view = None
    if wish is not None:
        progress = wish_progress(db, wish, made_at, end)
        lead, parts = parse_wish_text(wish.text)
        view = {
            "id": wish.id,
            # Plain, for the bubble (and app builds that predate lead/parts)
            "text": plain_wish_text(lead, parts),
            "lead": lead,
            "parts": parts,
            "count": wish.count,
            "progress": min(progress, wish.count),
            "bond_xp": wish.bond_xp,
            "complete": progress >= wish.count,
            "made_at": made_at,
        }
    return {
        "day_start": start,
        "day_end": end,
        "granted_today": index,
        "daily_limit": _pool.daily_limit if _pool else 0,
        "wish": view,
    }


class WishClaimError(Exception):
    pass


def claim_wish(db: Session, companion_id: str, now: datetime | None = None) -> WishClaim:
    # Only ever the current wish, so there's no id to pass
    now = now or utcnow()
    start, index, wish, made_at = _current(db, now)
    if _pool is None:
        raise WishClaimError("Wishes aren't set up")
    if wish is None:
        raise WishClaimError("That's every wish for today - more after the daily reset")
    if wish_progress(db, wish, made_at, start + timedelta(days=1)) < wish.count:
        raise WishClaimError("That wish hasn't come true yet")

    claim = WishClaim(
        day_start=start,
        index=index,
        wish_id=wish.id,
        companion_id=companion_id,
        bond_xp=wish.bond_xp,
        claimed_at=now,
    )
    db.add(claim)
    db.flush()
    return claim
