from __future__ import annotations

# The "since you last looked" queue: everything worth celebrating when the app opens,
# and the acknowledgement that marks it seen.
#
# Completions carry their own seen_at. Level, Bond and bounty "seen" markers live in
# a preference keyed by account, so switching accounts neither replays nor swallows
# the other one's moments.
from datetime import datetime

from sqlalchemy.orm import Session

from .bond import BondInfo
from .bounties import bounty_views, get_pool
from .companion_state import current_state
from .companions import Companion, display_name, get_companions
from .db.account import get_account
from .db.preferences import get_preference, set_preference
from .progress import mark_seen, recent_feed
from .trinkets import gifts_between, trinket_view
from .triumphs import get_seals, seal_views


def _seen_key() -> str | None:
    account = get_account()
    return f"celebrations_seen:{account.destiny_membership_id}" if account else None


def _bond_key(companion_id: str, prestige: int) -> str:
    # Each prestige round has its own "seen" marker, so climbing back up from Bond 1
    # celebrates again instead of staying quiet until it passes the old level.
    # Unprestiged companions keep their plain id.
    return companion_id if prestige == 0 else f"{companion_id}#{prestige}"


def _bond_levels(all_bonds: dict[str, BondInfo]) -> dict[str, int]:
    return {_bond_key(cid, b.prestige): b.level for cid, b in all_bonds.items()}


def _load_seen(level: int, bond_levels: dict[str, int]) -> dict:
    key = _seen_key()
    seen = get_preference(key) if key else None
    if seen is None:
        # First look: today's level and Bond count as already seen, or a fresh install would
        # celebrate every level you already had
        seen = {"level": level, "bond": dict(bond_levels), "bounties": {}}
        if key:
            set_preference(key, seen)
    return seen


def settle_after_history_change(db: Session) -> None:
    # Switching history mode moves the level and seals in one jump. Down (start fresh):
    # the seen level drops with it and lost seals are forgotten, so earning them back
    # celebrates. Up (import history): celebrated once, like any level-up.
    key = _seen_key()
    seen = get_preference(key) if key else None
    if seen is None:
        return
    level, _, _ = current_state(db)
    seen["level"] = min(seen["level"], level)
    complete = {s["id"] for s in seal_views(db) if s["complete"]}
    seen["seals"] = sorted(set(seen.get("seals", [])) & complete)
    set_preference(key, seen)


def _bond_up(companion: Companion, bond: BondInfo, before: int) -> dict:
    return {
        "companion_id": companion.id,
        "companion_name": display_name(companion),
        "from_level": before,
        "to_level": bond.level,
        # Colors this Bond-up unlocked: Bond skins on the first climb (after a prestige
        # they're all unlocked already), a prestige's skins on the climb after it. Skins that
        # need a seal arrive with the seal.
        "variants_unlocked": [
            {"id": v.id, "name": v.name}
            for v in companion.variants
            if v.seal is None and bond.prestige == v.prestige
            and before < v.bond_level <= bond.level
        ],
    }


def settle_report_bond_ups(
    db: Session, companion_ids: list[str], before: dict[str, BondInfo]
) -> list[dict]:
    # An expedition report shows its fireteam's Bond-ups itself, so they're marked seen
    # here instead of each getting a popup. Counted from the last level the player saw,
    # so an uncelebrated Bond-up from a run folds into the report too.
    level, all_bonds, _ = current_state(db)
    key = _seen_key()
    stored = get_preference(key) if key else None
    seen = _load_seen(level, _bond_levels(all_bonds))
    by_id = {c.id: c for c in get_companions()}
    ups = []
    for companion_id in companion_ids:
        companion = by_id.get(companion_id)
        bond, was = all_bonds.get(companion_id), before.get(companion_id)
        if companion is None or bond is None or was is None:
            continue
        bond_key = _bond_key(companion_id, bond.prestige)
        from_level = was.level
        if stored is not None and was.prestige == bond.prestige:
            from_level = min(from_level, seen["bond"].get(bond_key, 1))
        if bond.level > from_level:
            ups.append(_bond_up(companion, bond, from_level))
            seen["bond"][bond_key] = max(seen["bond"].get(bond_key, 1), bond.level)
    if key and ups:
        set_preference(key, seen)
    return ups


def pending(db: Session) -> dict:
    level, all_bonds, _ = current_state(db)
    seen = _load_seen(level, _bond_levels(all_bonds))

    bounties = bounty_views(db)
    week = bounties["week_start"].isoformat()
    announced = set(seen["bounties"].get(week, []))
    bounties_ready = [
        {"id": b["id"], "name": b["name"], "bond_xp": b["bond_xp"]}
        for b in bounties["bounties"]
        if b["complete"] and not b["claimed"] and b["id"] not in announced
    ]

    companions = get_companions()
    bond_ups = []
    for companion in companions:
        bond = all_bonds.get(companion.id)
        if bond is None:
            continue
        before = seen["bond"].get(_bond_key(companion.id, bond.prestige), 1)
        if bond.level > before:
            bond_ups.append(_bond_up(companion, bond, before))

    # Completed seals not celebrated yet. Seals that were already complete when this
    # arrived celebrate too - finding out you've already earned one is half the fun.
    celebrated = set(seen.get("seals", []))
    seals_completed = [
        {"id": s["id"], "name": s["name"], "title": s["title"], "color": s["color"],
         "icon": s["icon"], "art": s["art"]}
        for s in seal_views(db)
        if s["complete"] and s["id"] not in celebrated
    ]

    seen_level = seen["level"]
    return {
        # Oldest first, so they play back in the order they happened
        "completions": list(reversed(recent_feed(db, limit=None, unseen_only=True))),
        "bounties_ready": bounties_ready,
        "bond_ups": bond_ups,
        "level_up": {"from_level": seen_level, "to_level": level} if level > seen_level else None,
        "companions_unlocked": [
            {"id": c.id, "name": c.name, "unlock_level": c.unlock_level}
            for c in companions
            if seen_level < c.unlock_level <= level
        ],
        # Shown in the level-up, so the level ack covers them
        "trinkets_gifted": [trinket_view(t) for t in gifts_between(seen_level, level)],
        "seals_completed": seals_completed,
        "week_start": bounties["week_start"],
    }


def acknowledge(
    db: Session,
    *,
    goal_ids: list[str],
    level: int | None,
    bond_levels: dict[str, int],
    bounty_ids: list[str],
    week_start: datetime | None,
    seal_ids: list[str] | None = None,
) -> None:
    # Marks exactly what the app showed - anything that arrived mid-celebration stays
    # pending for next time
    mark_seen(db, goal_ids)

    key = _seen_key()
    if key is None:
        return
    level_now, all_bonds, _ = current_state(db)
    seen = _load_seen(level_now, _bond_levels(all_bonds))

    if level is not None:
        seen["level"] = max(seen["level"], level)
    # Only ids that exist are stored, so a bad request can't fill the preference with
    # junk. The app sends plain levels; they belong to each companion's current round.
    for companion_id, bond_level in bond_levels.items():
        bond = all_bonds.get(companion_id)
        if bond is None:
            continue
        bond_key = _bond_key(companion_id, bond.prestige)
        seen["bond"][bond_key] = max(seen["bond"].get(bond_key, 1), bond_level)
    pool = get_pool()
    known_bounties = {b.id for b in pool.bounties} if pool else set()
    bounty_ids = [b for b in bounty_ids if b in known_bounties]
    known_seals = {seal.id for seal in get_seals()}
    seal_ids = [s for s in seal_ids or [] if s in known_seals]
    if bounty_ids and week_start is not None:
        week = week_start.isoformat()
        # Only this week's list is kept - older weeks' bounties can't be claimed anyway
        seen["bounties"] = {week: sorted(set(seen["bounties"].get(week, [])) | set(bounty_ids))}
    if seal_ids:
        seen["seals"] = sorted(set(seen.get("seals", [])) | set(seal_ids))
    set_preference(key, seen)
