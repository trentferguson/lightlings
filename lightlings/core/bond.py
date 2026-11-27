from __future__ import annotations

import logging
from bisect import bisect_right
from dataclasses import dataclass, field
from datetime import UTC, datetime, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from pydantic import BaseModel
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from .bounties import BountyMatch, catalog_hashes, week_start
from .catalog import get_content_dir
from .companions import get_companions
from .config import load_config
from .db import (
    ActivityRun,
    BountyClaim,
    Character,
    CompanionEquip,
    CompanionPrestige,
    Content,
    Expedition,
    Goal,
    WishClaim,
    utcnow,
)
from .db.account import get_account
from .db.preferences import get_preference, set_preference
from .matcher import FRESH
from .traits import RunContext, RunTraits
from .wishes import day_start

logger = logging.getLogger(__name__)

# Bond: each companion's own level, earned by completed runs of tracked PvE
# activities with it equipped, plus claimed bounties, granted wishes and collected
# expeditions. Never stored - computed from those. Rules: content/bond/bond.yaml


class CurveDef(BaseModel):
    max_level: int
    base_cost: int
    cost_step: int


class CategoryDef(BaseModel):
    id: str
    name: str
    base_xp: int
    match: BountyMatch


class BonusesDef(BaseModel):
    solo: float
    deathless: float
    personal_best: float
    first_this_week: float


class BondRules(BaseModel):
    curve: CurveDef
    categories: list[CategoryDef]
    bonuses: BonusesDef
    joined_midway: float


_rules: BondRules | None = None

# Fallback if bond.yaml is missing (tests, fresh checkouts)
DEFAULT_CURVE = CurveDef(max_level=10, base_cost=200, cost_step=100)


def get_bond_rules_path() -> Path:
    return get_content_dir() / "bond" / "bond.yaml"


def load_bond_rules(path: Path | None = None) -> BondRules | None:
    global _rules
    path = path or get_bond_rules_path()
    if not path.exists():
        logger.warning("No Bond rules at %s - runs won't earn Bond", path)
        _rules = None
        return None
    _rules = BondRules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    logger.info("Bond rules loaded: %d activity categories", len(_rules.categories))
    _check_categories(_rules)
    return _rules


def _check_categories(rules: BondRules) -> None:
    # Traits and specialties name Bond categories, so a typo can only be caught once
    # both are loaded
    known = {c.id for c in rules.categories}
    for companion in get_companions():
        for trait in companion.traits:
            unknown = set(trait.categories()) - known
            if unknown:
                logger.warning(
                    "Companion '%s' trait '%s' names unknown Bond categories %s - "
                    "it won't apply to them", companion.id, trait.id, sorted(unknown),
                )
        specialty = companion.specialty if isinstance(companion.specialty, list) else []
        unknown = set(specialty) - known
        if unknown:
            logger.warning(
                "Companion '%s' specialty names unknown Bond categories %s",
                companion.id, sorted(unknown),
            )


def get_bond_rules() -> BondRules | None:
    return _rules


@dataclass(frozen=True)
class BondInfo:
    # This round's level - starts over at 1 after each prestige
    level: int
    # Lifetime Bond XP, every round included
    total_xp: int
    xp_into_level: int
    # None at max Bond
    xp_for_next_level: int | None
    prestige: int = 0
    # Highest level ever reached - what skins and other unlocks check, so prestiging
    # never takes one away
    best_level: int = 1


def _curve() -> CurveDef:
    return _rules.curve if _rules else DEFAULT_CURVE


def bond_cost(level: int) -> int:
    curve = _curve()
    return curve.base_cost + curve.cost_step * (level - 1)


def max_bond_level() -> int:
    return _curve().max_level


def max_bond_cost() -> int:
    # Bond XP from level 1 to max - what one prestige uses up
    return sum(bond_cost(level) for level in range(1, _curve().max_level))


def bond_for_xp(total_xp: int, prestige: int = 0) -> BondInfo:
    # Each prestige uses up one full climb; anything earned past max carries over.
    # Clamped in case the curve was retuned.
    max_level = _curve().max_level
    level, remaining = 1, max(0, total_xp - prestige * max_bond_cost())
    while level < max_level and remaining >= bond_cost(level):
        remaining -= bond_cost(level)
        level += 1
    at_max = level == max_level
    return BondInfo(
        level=level,
        total_xp=total_xp,
        xp_into_level=0 if at_max else remaining,
        xp_for_next_level=None if at_max else bond_cost(level),
        prestige=prestige,
        best_level=max_level if prestige else level,
    )


def starter_companion_id() -> str | None:
    # Everyone starts with the lowest-level companion (the chicken), so it's who was
    # equipped before any history exists
    companions = get_companions()
    return companions[0].id if companions else None


def record_equip(db: Session, companion_id: str) -> None:
    latest = db.query(CompanionEquip).order_by(CompanionEquip.equipped_at.desc()).first()
    if latest is None or latest.companion_id != companion_id:
        db.add(CompanionEquip(companion_id=companion_id, equipped_at=utcnow()))


class EquipTimeline:
    def __init__(self, db: Session) -> None:
        equips = db.query(CompanionEquip).order_by(CompanionEquip.equipped_at).all()
        self._times = [e.equipped_at for e in equips]
        self._ids = [e.companion_id for e in equips]
        self._starter = starter_companion_id()

    def at(self, when: datetime) -> str | None:
        i = bisect_right(self._times, when)
        return self._ids[i - 1] if i else self._starter


@dataclass
class RunAward:
    instance_id: int
    period: datetime
    companion_id: str
    activity_name: str
    category_name: str
    base_xp: int
    # (label, multiplier) for each modifier that applied, in order
    modifiers: list[tuple[str, float]] = field(default_factory=list)
    xp: int = 0
    # Stable keys for those modifiers (solo, deathless, personal_best, first_this_week,
    # joined_midway, perk = a trait applied). The app keys chatter off these, so the
    # labels can change freely.
    tags: list[str] = field(default_factory=list)
    trait_id: str | None = None


def _hash_names(db: Session) -> dict[int, tuple[str, str]]:
    # activity hash -> (content id, display name), so every hash of one activity (e.g.
    # a mission's two Legendary hashes) groups together
    names: dict[int, tuple[str, str]] = {}
    rows = (
        db.query(Goal.activity_hashes, Content.id, Content.name)
        .join(Content, Goal.content_id == Content.id)
        .filter(Goal.verify_method == "activity")
    )
    for hashes, content_id, name in rows:
        for h in hashes or []:
            names.setdefault(h, (content_id, name))
    return names


class _BondClock:
    # Each companion's Bond as of any moment, so a trait gated on Bond 5 only boosts
    # runs from after it got there. Runs are added as run_awards walks them; everything
    # else is looked up by time.
    def __init__(self, db: Session) -> None:
        self._run_xp: dict[str, int] = {}
        other: dict[str, list[tuple[datetime, int]]] = {}
        for companion_id, xp, when in db.query(
            BountyClaim.companion_id, BountyClaim.bond_xp, BountyClaim.claimed_at
        ):
            other.setdefault(companion_id, []).append((when, xp))
        for companion_id, xp, when in db.query(
            WishClaim.companion_id, WishClaim.bond_xp, WishClaim.claimed_at
        ):
            other.setdefault(companion_id, []).append((when, xp))
        collected = db.query(
            Expedition.companion_ids, Expedition.bond_xp, Expedition.collected_at
        ).filter(Expedition.collected_at.is_not(None))
        for companion_ids, xp, when in collected:
            for companion_id in companion_ids:
                other.setdefault(companion_id, []).append((when, xp))
        # Sorted times + running totals, for a bisect per lookup
        self._other: dict[str, tuple[list[datetime], list[int]]] = {}
        for companion_id, entries in other.items():
            entries.sort()
            running, totals = 0, []
            for _, xp in entries:
                running += xp
                totals.append(running)
            self._other[companion_id] = ([w for w, _ in entries], totals)
        self._prestiges: dict[str, list[datetime]] = {}
        for companion_id, when in db.query(
            CompanionPrestige.companion_id, CompanionPrestige.prestiged_at
        ).order_by(CompanionPrestige.prestiged_at):
            self._prestiges.setdefault(companion_id, []).append(when)

    def add_run(self, companion_id: str, xp: int) -> None:
        self._run_xp[companion_id] = self._run_xp.get(companion_id, 0) + xp

    def at(self, companion_id: str, when: datetime) -> tuple[int, int]:
        times, totals = self._other.get(companion_id, ([], []))
        i = bisect_right(times, when)
        total = self._run_xp.get(companion_id, 0) + (totals[i - 1] if i else 0)
        prestiges = bisect_right(self._prestiges.get(companion_id, []), when)
        return bond_for_xp(total, prestiges).best_level, prestiges


TIMEZONE_KEY = "timezone"


def valid_timezone(name: str) -> bool:
    try:
        ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return False
    return True


def player_zone() -> tzinfo:
    # The player's time zone, for traits like "runs after 10pm" and trinket conditions:
    # the one their phone reports (PUT /api/settings/timezone), else LL_TIMEZONE. Hosted
    # can't use one process-wide zone for everyone.
    stored = get_preference(TIMEZONE_KEY) or {}
    name = stored.get("name") or load_config().timezone
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        logger.warning("Unknown time zone '%s' - using UTC", name)
        return UTC


def set_player_zone(name: str) -> None:
    set_preference(TIMEZONE_KEY, {"name": name})


def _dedupe(runs: list[ActivityRun]) -> list[ActivityRun]:
    # The same instance can be listed under two characters: keep one copy, preferring
    # a completed one, in time order
    best: dict[int, ActivityRun] = {}
    for run in runs:
        kept = best.get(run.instance_id)
        if kept is None or (run.completed and not kept.completed):
            best[run.instance_id] = run
    return sorted(best.values(), key=lambda r: (r.period, r.instance_id))


def _resolved_categories(
    db: Session, rules: BondRules
) -> list[tuple[CategoryDef, set[int], set[int]]]:
    return [
        (c, set(c.match.modes), catalog_hashes(db, c.match.catalog)) for c in rules.categories
    ]


def _bond_filter(categories: list[tuple[CategoryDef, set[int], set[int]]]):
    all_modes = set().union(*(m for _, m, _ in categories))
    all_hashes = set().union(*(h for _, _, h in categories))
    conditions = []
    if all_modes:
        conditions.append(ActivityRun.mode.in_(all_modes))
    if all_hashes:
        conditions.append(ActivityRun.activity_hash.in_(all_hashes))
    return or_(*conditions) if conditions else None


def bond_run_filter(db: Session):
    # Which runs can earn Bond, as a SQL filter (None if the rules aren't loaded). Sync
    # uses it to pick the runs worth a PGCR.
    if _rules is None:
        return None
    return _bond_filter(_resolved_categories(db, _rules))


def run_awards(db: Session) -> list[RunAward]:
    rules = _rules
    account = get_account()
    if rules is None or account is None or account.tracking_started_at is None:
        return []
    tracking_start = account.tracking_started_at
    # Fresh mode: only post-signup runs set personal bests, so the bonus is earnable at once
    pb_since = tracking_start if account.history_mode == FRESH else datetime.min

    categories = _resolved_categories(db, rules)

    def category_for(run: ActivityRun) -> CategoryDef | None:
        for cat, modes, hashes in categories:
            if run.mode in modes or run.activity_hash in hashes:
                return cat
        return None

    bond_filter = _bond_filter(categories)
    if bond_filter is None:
        return []

    # Every matching run, failed ones included (traits count attempts and wipes).
    # Pre-tracking runs earn nothing but still set personal bests (full mode only),
    # "first this week" order and streaks.
    runs = _dedupe(db.query(ActivityRun).filter(bond_filter).all())

    names = _hash_names(db)
    classes = {
        c.character_id: c.class_type for c in db.query(Character).all()
    }
    timeline = EquipTimeline(db)
    traits = {c.id: RunTraits(c.traits) for c in get_companions() if c.traits}
    clock = _BondClock(db)
    zone = player_zone()
    best_time: dict[str, int] = {}
    seen_weeks: set[tuple[str, datetime]] = set()
    deathless_streak = 0
    failed_since_clear: dict[str, int] = {}
    today: datetime | None = None
    today_runs: list[str] = []
    last_clear: tuple[datetime, str] | None = None
    awards: list[RunAward] = []

    for run in runs:
        category = category_for(run)
        if category is None:
            continue
        group, activity_name = names.get(run.activity_hash, (f"hash:{run.activity_hash}", None))

        if not run.completed:
            # A wipe or leaving: no Bond, but it's an attempt, and deaths end a streak
            failed_since_clear[group] = failed_since_clear.get(group, 0) + 1
            if run.deaths:
                deathless_streak = 0
            continue

        full_run = run.start_seconds == 0
        week_key = (group, week_start(run.period))

        modifiers: list[tuple[str, float]] = []
        tags: list[str] = []
        if run.start_seconds is not None and not full_run:
            modifiers.append(("Joined midway", rules.joined_midway))
            tags.append("joined_midway")
        if run.player_count == 1:
            modifiers.append(("Solo", rules.bonuses.solo))
            tags.append("solo")
        if run.deaths == 0:
            modifiers.append(("Deathless", rules.bonuses.deathless))
            tags.append("deathless")
        if week_key not in seen_weeks:
            modifiers.append(("First this week", rules.bonuses.first_this_week))
            tags.append("first_this_week")
        time = run.time_played_seconds
        if full_run and time and group in best_time and time < best_time[group]:
            modifiers.append(("Personal best", rules.bonuses.personal_best))
            tags.append("personal_best")

        deathless_streak = deathless_streak + 1 if run.deaths == 0 else 0
        day = day_start(run.period)
        if day != today:
            today, today_runs = day, []
        today_runs.append(group)
        ctx = RunContext(
            category_id=category.id,
            activity=group,
            tags=list(tags),
            deaths=run.deaths,
            minutes=time / 60 if time else None,
            players=run.player_count,
            local_time=run.period.replace(tzinfo=UTC).astimezone(zone),
            deathless_streak=deathless_streak,
            runs_today=len(today_runs),
            different_activities_today=len(set(today_runs)),
            same_activity_again=last_clear is not None and last_clear[1] == group,
            attempt=failed_since_clear.get(group, 0) + 1,
            days_away=(run.period - last_clear[0]).total_seconds() / 86400 if last_clear else None,
            class_type=classes.get(run.character_id),
            stats=run.pgcr_stats,
        )

        # Records update whether or not this run earns Bond
        seen_weeks.add(week_key)
        if (
            full_run and time and run.period >= pb_since
            and (group not in best_time or time < best_time[group])
        ):
            best_time[group] = time
        failed_since_clear[group] = 0
        last_clear = (run.period, group)

        if run.period < tracking_start:
            continue
        companion_id = timeline.at(run.period)
        if companion_id is None:
            continue
        # The strongest trait that fits, if it was unlocked by then
        companion_traits = traits.get(companion_id)
        hit = (
            companion_traits.best(ctx, *clock.at(companion_id, run.period))
            if companion_traits else None
        )
        if hit:
            modifiers.append((hit.trait.name, hit.factor))
            tags.append("perk")

        xp = float(category.base_xp)
        for _, factor in modifiers:
            xp *= factor
        award = RunAward(
            instance_id=run.instance_id,
            period=run.period,
            companion_id=companion_id,
            activity_name=activity_name or category.name,
            category_name=category.name,
            base_xp=category.base_xp,
            modifiers=modifiers,
            xp=round(xp),
            tags=tags,
            trait_id=hit.trait.id if hit else None,
        )
        clock.add_run(companion_id, award.xp)
        awards.append(award)

    return awards


def bond_xp_by_companion(db: Session) -> dict[str, int]:
    totals: dict[str, int] = {}
    for award in run_awards(db):
        totals[award.companion_id] = totals.get(award.companion_id, 0) + award.xp
    for companion_id, xp in db.query(BountyClaim.companion_id, BountyClaim.bond_xp):
        totals[companion_id] = totals.get(companion_id, 0) + xp
    for companion_id, xp in db.query(WishClaim.companion_id, WishClaim.bond_xp):
        totals[companion_id] = totals.get(companion_id, 0) + xp
    # Expeditions pay every companion on them once the report is collected
    collected = db.query(Expedition.companion_ids, Expedition.bond_xp).filter(
        Expedition.collected_at.is_not(None)
    )
    for companion_ids, xp in collected:
        for companion_id in companion_ids:
            totals[companion_id] = totals.get(companion_id, 0) + xp
    return totals


def prestige_counts(db: Session) -> dict[str, int]:
    rows = (
        db.query(CompanionPrestige.companion_id, func.count(CompanionPrestige.id))
        .group_by(CompanionPrestige.companion_id)
    )
    return dict(rows)


def bonds(db: Session) -> dict[str, BondInfo]:
    totals = bond_xp_by_companion(db)
    prestiges = prestige_counts(db)
    return {
        c.id: bond_for_xp(totals.get(c.id, 0), prestiges.get(c.id, 0)) for c in get_companions()
    }


class PrestigeError(Exception):
    pass


def prestige(db: Session, companion_id: str) -> BondInfo:
    bond = bonds(db).get(companion_id)
    if bond is None:
        raise PrestigeError(f"Unknown companion '{companion_id}'")
    if bond.xp_for_next_level is not None:
        raise PrestigeError(f"Prestige needs max Bond (Bond {_curve().max_level})")
    db.add(CompanionPrestige(companion_id=companion_id, bond_xp_at=bond.total_xp))
    db.flush()
    return bonds(db)[companion_id]
