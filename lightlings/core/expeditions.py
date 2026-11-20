from __future__ import annotations

import logging
import random
import string
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import combinations
from pathlib import Path

import yaml
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .bond import BondInfo, get_bond_rules, run_awards
from .catalog import get_content_dir
from .companion_state import current_state
from .companions import Companion, display_name, display_names, get_companions
from .config import load_config
from .db import Completion, Content, Expedition, Goal, utcnow
from .trinkets import (
    Trinket,
    ability_view,
    display_for,
    found_trinkets,
    rarity_view,
    top_rarity,
    trinket_by_id,
    trinket_view,
)
from .trinkets import roll as roll_trinket
from .wishes import day_start

logger = logging.getLogger(__name__)

# Expeditions: benched companions go on runs of their own. Rules and report lines
# are in content/expeditions/expeditions.yaml.
#
# Only sent expeditions are stored. The daily board is derived (seeded by the day),
# and a return time is the send time minus a speed-up for each run since.


class SuccessDef(BaseModel):
    per_extra_companion: float
    per_bond_level: float
    specialty: float
    cap: float


class LootDef(BaseModel):
    chance: float
    # Each rarity tier is weighted this much more than the one below it
    rarity_boost: float = 1.0

    @model_validator(mode="after")
    def _sane(self) -> LootDef:
        if not 0 <= self.chance <= 1:
            raise ValueError("loot chance must be between 0 and 1")
        if self.rarity_boost <= 0:
            raise ValueError("rarity_boost must be above 0")
        return self


class RewardsDef(BaseModel):
    # Bond is per companion; loot is one roll for the whole fireteam
    bond: int
    loot: LootDef | None = None


class LootRulesDef(BaseModel):
    failure_chance: float = 0.5
    # Each matching specialist adds this to rarity_boost
    specialist_boost: float = 0.15
    # Bad-luck protection: the top rarity's weight grows by this much for every
    # expedition since the last top-rarity drop
    pity_step: float = 0.25


class TypeDef(BaseModel):
    kind: str
    name: str
    fireteam: int
    hours: float
    base_success: float
    # Bond categories (bond.yaml) to match against companion specialties
    categories: list[str] = []
    rewards: RewardsDef

    @model_validator(mode="after")
    def _sane(self) -> TypeDef:
        if self.fireteam < 1:
            raise ValueError(f"{self.kind}: fireteam must be at least 1")
        if self.hours <= 0:
            raise ValueError(f"{self.kind}: hours must be above 0")
        if not 0 < self.base_success <= 1:
            raise ValueError(f"{self.kind}: base_success must be between 0 and 1")
        return self


REPORT_PLACEHOLDERS: dict[str, set[str]] = {
    "start": {"fireteam", "activity"},
    "specialty": {"fireteam", "activity", "companion"},
    "alone": {"fireteam", "activity"},
    "success": {"fireteam", "activity"},
    "failure": {"fireteam", "activity"},
    "found": {"fireteam", "activity", "companion"},
    "trinket": {"fireteam", "activity", "companion", "trinket"},
}


def _check_placeholders(line: str, allowed: set[str], section: str) -> None:
    # A typo like {activty} fails at startup, not inside a report
    used = {f for _, f, _, _ in string.Formatter().parse(line) if f is not None}
    unknown = used - allowed
    if unknown:
        hint = ", ".join(f"{{{p}}}" for p in sorted(allowed))
        raise ValueError(
            f"report line '{line}' uses {sorted(unknown)} - {section} lines can use: {hint}"
        )


class ReportDef(BaseModel):
    start: list[str]
    specialty: list[str] = []
    alone: list[str] = []
    success: list[str]
    failure: list[str]
    found: list[str] = []
    trinket: list[str] = []

    @model_validator(mode="after")
    def _placeholders(self) -> ReportDef:
        for section, allowed in REPORT_PLACEHOLDERS.items():
            for line in getattr(self, section):
                _check_placeholders(line, allowed, section)
        return self


# {a} and {b} are the pair, in fireteam order
FRIEND_PLACEHOLDERS = {"a", "b", "fireteam", "activity"}


class FriendTierDef(BaseModel):
    # Shared expeditions it takes to reach this tier
    at: int
    name: str
    success: float = 0
    lines: list[str] = []

    @model_validator(mode="after")
    def _sane(self) -> FriendTierDef:
        if self.at < 1:
            raise ValueError(f"friendship tier '{self.name}': at must be at least 1")
        for line in self.lines:
            _check_placeholders(line, FRIEND_PLACEHOLDERS, f"friendship tier '{self.name}'")
        return self


class FriendPairDef(BaseModel):
    # Hand-written lines for one duo, used instead of the tier lines
    companions: list[str]
    lines: list[str]

    @model_validator(mode="after")
    def _sane(self) -> FriendPairDef:
        if len(self.companions) != 2 or self.companions[0] == self.companions[1]:
            raise ValueError("a friendship pair names exactly two different companions")
        for line in self.lines:
            _check_placeholders(line, FRIEND_PLACEHOLDERS, "friendship pair")
        return self

    @property
    def key(self) -> tuple[str, str]:
        return pair_of(*self.companions)


class FriendshipDef(BaseModel):
    tiers: list[FriendTierDef] = []
    pairs: list[FriendPairDef] = []

    @field_validator("tiers")
    @classmethod
    def _ascending(cls, tiers: list[FriendTierDef]) -> list[FriendTierDef]:
        ats = [t.at for t in tiers]
        if ats != sorted(set(ats)):
            raise ValueError("friendship tiers must go up, each needing more trips than the last")
        return tiers


class ExpeditionRules(BaseModel):
    board_size: int
    run_speedup_minutes: float
    max_speedup: float
    failure_bond: float
    success: SuccessDef
    types: list[TypeDef]
    report: ReportDef
    loot: LootRulesDef = LootRulesDef()
    friendship: FriendshipDef = FriendshipDef()

    @field_validator("types")
    @classmethod
    def _unique_kinds(cls, types: list[TypeDef]) -> list[TypeDef]:
        kinds = [t.kind for t in types]
        if len(kinds) != len(set(kinds)):
            raise ValueError("each kind can only appear once in types")
        return types

    def type_for(self, kind: str) -> TypeDef | None:
        return next((t for t in self.types if t.kind == kind), None)


_rules: ExpeditionRules | None = None


def get_expeditions_path() -> Path:
    return get_content_dir() / "expeditions" / "expeditions.yaml"


def load_expeditions(path: Path | None = None) -> ExpeditionRules | None:
    global _rules
    path = path or get_expeditions_path()
    if not path.exists():
        logger.warning("No expedition rules at %s - expeditions disabled", path)
        _rules = None
        return None
    _rules = ExpeditionRules.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    logger.info("Expeditions loaded: %s", ", ".join(t.kind for t in _rules.types))
    _check_categories(_rules)
    _check_pairs(_rules)
    return _rules


def _check_pairs(rules: ExpeditionRules) -> None:
    # Companions load first, so a typo'd duo is caught here
    known = {c.id for c in get_companions()}
    if not known:
        return
    for pair in rules.friendship.pairs:
        unknown = set(pair.companions) - known
        if unknown:
            logger.warning("Friendship pair %s names unknown companions %s",
                           pair.companions, sorted(unknown))


def _check_categories(rules: ExpeditionRules) -> None:
    # Bond rules load first, so a specialty typo can be caught here
    bond_rules = get_bond_rules()
    if bond_rules is None:
        return
    known = {c.id for c in bond_rules.categories}
    for t in rules.types:
        unknown = set(t.categories) - known
        if unknown:
            logger.warning(
                "Expedition type '%s' names unknown Bond categories %s - "
                "no specialty will match them",
                t.kind, sorted(unknown),
            )


def get_expedition_rules() -> ExpeditionRules | None:
    return _rules


class ExpeditionError(Exception):
    pass


@dataclass(frozen=True)
class Offer:
    slot: int
    content_id: str
    activity: str
    location: str | None
    type: TypeDef


def _destinations(db: Session, rules: ExpeditionRules, as_of: datetime) -> list[Content]:
    # Somewhere you can send them = something you'd completed by the day's reset.
    # Using the reset instead of "now" keeps the board stable all day.
    return (
        db.query(Content)
        .join(Goal, Goal.content_id == Content.id)
        .join(Completion, Completion.goal_id == Goal.id)
        .filter(
            Content.kind.in_([t.kind for t in rules.types]),
            Content.available.is_(True),
            or_(Completion.completed_at.is_(None), Completion.completed_at <= as_of),
        )
        .distinct()
        .order_by(Content.id)
        .all()
    )


def board(db: Session, start: datetime) -> list[Offer]:
    rules = _rules
    if rules is None:
        return []
    # Seeded by the day so the board is the same however often it's built. Round-robin
    # over kinds so a long list of lost sectors doesn't crowd out the one dungeon.
    rng = random.Random(f"{start.isoformat()}#expeditions")
    by_kind: dict[str, list[Content]] = {}
    for content in _destinations(db, rules, start):
        by_kind.setdefault(content.kind, []).append(content)
    kinds = sorted(by_kind)
    rng.shuffle(kinds)
    for kind in kinds:
        rng.shuffle(by_kind[kind])

    picks: list[Content] = []
    while len(picks) < rules.board_size and any(by_kind.values()):
        for kind in kinds:
            if by_kind[kind] and len(picks) < rules.board_size:
                picks.append(by_kind[kind].pop())

    return [
        Offer(slot=i, content_id=c.id, activity=c.name, location=c.location,
              type=rules.type_for(c.kind))
        for i, c in enumerate(picks)
    ]


def has_specialty(companion: Companion, expedition_type: TypeDef) -> bool:
    # "any" is the all-rounder (the Chicken): it counts on every expedition
    if companion.specialty == "any":
        return True
    return bool(set(companion.specialty) & set(expedition_type.categories))


def success_parts(
    expedition_type: TypeDef, team: list[Companion], team_bonds: list[BondInfo],
    friends: list[Friends] | None = None, boosts: Boosts | None = None,
) -> list[tuple[str, float]]:
    # The success chance piece by piece: (kind, amount). The chance is the sum of these,
    # so what the app shows can't drift from what's rolled. Going over the cap adds a
    # negative "cap" piece. A new bonus goes here or it's missing from both.
    s = _rules.success
    # Average, not total, or a full dungeon team would be a sure thing. Best level ever,
    # so prestiging never makes a companion worse at expeditions.
    avg_bond = sum(b.best_level for b in team_bonds) / len(team_bonds)
    parts = [
        ("base", expedition_type.base_success),
        ("fireteam", s.per_extra_companion * (len(team) - 1)),
        ("bond", s.per_bond_level * (avg_bond - 1)),
        ("specialty", s.specialty * sum(has_specialty(c, expedition_type) for c in team)),
        ("friends", sum(f.tier.success for f in friends or [] if f.tier)),
        ("trinkets", boosts.success if boosts else 0),
    ]
    total = sum(amount for _kind, amount in parts)
    if total > s.cap:
        parts.append(("cap", s.cap - total))
    return [(kind, round(amount, 4)) for kind, amount in parts if kind == "base" or amount]


def success_chance(
    expedition_type: TypeDef, team: list[Companion], team_bonds: list[BondInfo],
    friends: list[Friends] | None = None, boosts: Boosts | None = None,
) -> float:
    parts = success_parts(expedition_type, team, team_bonds, friends, boosts)
    return round(sum(amount for _kind, amount in parts), 4)


# A companion on the fireteam brings the trinkets it displays, and their abilities
# work on the trip. Decided at send and stored with the expedition.


@dataclass(frozen=True)
class Carried:
    companion: Companion
    trinket: Trinket


@dataclass(frozen=True)
class Boosts:
    success: float = 0
    loot_chance: float = 1
    rarity_boost: float = 0
    # Share of the trip left after `faster` abilities
    time: float = 1


def carried_trinkets(
    db: Session, expedition_type: TypeDef, team: list[Companion], team_bonds: list[BondInfo],
) -> list[Carried]:
    owned = set(found_trinkets(db))
    carried: list[Carried] = []
    for companion, bond in zip(team, team_bonds, strict=True):
        for trinket_id in display_for(companion.id, bond, owned).values():
            trinket = trinket_by_id(trinket_id) if trinket_id else None
            if (
                trinket is not None and trinket.ability is not None
                and trinket.ability.applies(expedition_type.kind)
                # Two companions can show the same trinket; it only works once
                and all(c.trinket.id != trinket.id for c in carried)
            ):
                carried.append(Carried(companion, trinket))
    return carried


def combine(carried: list[Carried]) -> Boosts:
    # Success and rarity add up; drop chance and trip length multiply, so several
    # `faster` trinkets can never make a trip instant
    success, loot_chance, rarity_boost, time = 0.0, 1.0, 0.0, 1.0
    for c in carried:
        ability = c.trinket.ability
        if ability.effect_kind == "success":
            success += ability.value
        elif ability.effect_kind == "loot_chance":
            loot_chance *= ability.value
        elif ability.effect_kind == "rarity_boost":
            rarity_boost += ability.value
        elif ability.effect_kind == "faster":
            time *= 1 - ability.value
    return Boosts(round(success, 4), round(loot_chance, 4), round(rarity_boost, 4),
                  round(time, 4))


def trip_hours(expedition_type: TypeDef, boosts: Boosts) -> float:
    return round(expedition_type.hours * boosts.time, 2)


def loot_chance(expedition_type: TypeDef, boosts: Boosts) -> float:
    # Chance of a trinket on success (a wipe multiplies it by failure_chance)
    loot_def = expedition_type.rewards.loot
    return min(1.0, loot_def.chance * boosts.loot_chance) if loot_def else 0.0


def carried_view(c: Carried) -> dict:
    t = c.trinket
    return {
        "companion_id": c.companion.id,
        "trinket_id": t.id,
        "name": t.name,
        **rarity_view(t.rarity),
        "ability": ability_view(t.ability),
    }


def _fireteam_name(team: list[Companion]) -> str:
    # Names as of sending - the report is written then
    current = display_names()
    names = [current.get(c.id, c.name) for c in team]
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def write_report(
    rng: random.Random, expedition_type: TypeDef, activity: str,
    team: list[Companion], success: bool, friends: list[Friends] | None = None,
    carried: list[Carried] | None = None, trinket_rng: random.Random | None = None,
) -> list[str]:
    report = _rules.report
    values = {"fireteam": _fireteam_name(team), "activity": activity}
    lines = [rng.choice(report.start).format(**values)]
    specialists = [c for c in team if has_specialty(c, expedition_type)]
    if specialists and report.specialty:
        star = rng.choice(specialists)
        lines.append(
            rng.choice(report.specialty).format(**values, companion=display_name(star))
        )
    elif len(team) == 1 and report.alone:
        lines.append(rng.choice(report.alone).format(**values))
    if carried and report.trinket:
        # Own random stream, so carrying a trinket doesn't reshuffle the rest of the report
        trinket_rng = trinket_rng or rng
        pick = trinket_rng.choice(carried)
        lines.append(trinket_rng.choice(report.trinket).format(
            **values, companion=display_name(pick.companion), trinket=pick.trinket.name,
        ))
    friend_line = _friend_line(rng, team, friends or [], values)
    if friend_line:
        lines.append(friend_line)
    lines.append(rng.choice(report.success if success else report.failure).format(**values))
    return lines


# Companions who go on expeditions together become friends. Nothing is stored: a
# pair's friendship is how many collected expeditions they shared (wipes count),
# so it grows when you read the report.

Pair = tuple[str, str]


def pair_of(a: str, b: str) -> Pair:
    # Order-free: (crow, engram) is the same pair as (engram, crow)
    return (a, b) if a < b else (b, a)


@dataclass(frozen=True)
class Friends:
    pair: Pair
    trips: int
    tier: FriendTierDef | None


def shared_trips(db: Session, as_of: datetime | None = None) -> Counter[Pair]:
    query = db.query(Expedition.companion_ids).filter(Expedition.collected_at.isnot(None))
    if as_of is not None:
        query = query.filter(Expedition.collected_at <= as_of)
    counts: Counter[Pair] = Counter()
    for (team,) in query:
        counts.update(pair_of(a, b) for a, b in combinations(team, 2))
    return counts


def friend_tier(trips: int) -> FriendTierDef | None:
    tiers = _rules.friendship.tiers if _rules else []
    reached = [t for t in tiers if trips >= t.at]
    return reached[-1] if reached else None


def _next_tier(trips: int) -> FriendTierDef | None:
    tiers = _rules.friendship.tiers if _rules else []
    return next((t for t in tiers if trips < t.at), None)


def team_friends(companion_ids: list[str], trips: Counter[Pair]) -> list[Friends]:
    pairs = {pair_of(a, b) for a, b in combinations(companion_ids, 2)}
    friends = [Friends(p, trips[p], friend_tier(trips[p])) for p in pairs]
    return sorted(friends, key=lambda f: (-f.trips, f.pair))


def _pair_def(pair: Pair) -> FriendPairDef | None:
    defs = _rules.friendship.pairs if _rules else []
    return next((d for d in defs if d.key == pair and d.lines), None)


def _friend_line(
    rng: random.Random, team: list[Companion], friends: list[Friends], values: dict
) -> str | None:
    # One line about the closest pair: their own lines if they have any, else their
    # tier's. Ties go to a pair with its own lines.
    close = [f for f in friends if f.tier]
    if not close:
        return None
    best = min(close, key=lambda f: (-f.trips, _pair_def(f.pair) is None, f.pair))
    own = _pair_def(best.pair)
    pool = own.lines if own else best.tier.lines
    if not pool:
        return None
    # A duo's own lines follow its `companions` order for {a}/{b}; tier lines follow
    # the fireteam order
    by_id = {c.id: c for c in team}
    a, b = own.companions if own else [c.id for c in team if c.id in best.pair]
    return rng.choice(pool).format(
        **values, a=display_name(by_id[a]), b=display_name(by_id[b])
    )


def friendship_view(pair: Pair, trips: int) -> dict:
    tier = friend_tier(trips)
    upcoming = _next_tier(trips)
    tiers = _rules.friendship.tiers if _rules else []
    return {
        "companion_ids": list(pair),
        "trips": trips,
        "tier": tier.name if tier else None,
        # 1 = first tier, 0 = none yet
        "tier_rank": tiers.index(tier) + 1 if tier else 0,
        "tier_count": len(tiers),
        "bonus": tier.success if tier else 0,
        "next_tier": upcoming.name if upcoming else None,
        "next_at": upcoming.at if upcoming else None,
    }


def friendships_view(trips: Counter[Pair]) -> list[dict]:
    return [
        friendship_view(pair, n)
        for pair, n in sorted(trips.items(), key=lambda kv: (-kv[1], kv[0]))
        if n > 0
    ]


def friends_of(companion_id: str, trips: Counter[Pair]) -> list[dict]:
    # Closest first - the first is its best friend
    out = []
    for view in friendships_view(trips):
        if companion_id in view["companion_ids"]:
            other = next(c for c in view["companion_ids"] if c != companion_id)
            out.append({"companion_id": other, **view})
    return out


def friendship_ups(
    companion_ids: list[str], before: Counter[Pair], after: Counter[Pair]
) -> list[dict]:
    return [
        friendship_view(f.pair, f.trips)
        for f in team_friends(companion_ids, after)
        if f.tier and friend_tier(before[f.pair]) is not f.tier
    ]


def tracked_run_times(db: Session) -> list[datetime]:
    return [award.period for award in run_awards(db)]


def returns_at(expedition: Expedition, run_times: list[datetime]) -> tuple[datetime, int]:
    # Real time minus a little for every run finished while they were out (capped, so a
    # night of playing can't bring a dungeon team home at once)
    rules = _rules
    runs = sum(1 for t in run_times if expedition.sent_at <= t < expedition.base_returns_at)
    duration = expedition.base_returns_at - expedition.sent_at
    cut = min(timedelta(minutes=rules.run_speedup_minutes * runs), duration * rules.max_speedup)
    return expedition.base_returns_at - cut, runs


def away_until(db: Session, now: datetime | None = None) -> dict[str, datetime]:
    # Companions out right now, and when they're back. Once back they're free, even if
    # the report isn't collected yet.
    now = now or utcnow()
    if _rules is None:
        return {}
    run_times = tracked_run_times(db)
    away: dict[str, datetime] = {}
    for expedition in db.query(Expedition).filter(Expedition.collected_at.is_(None)):
        back, _ = returns_at(expedition, run_times)
        if back > now:
            for companion_id in expedition.companion_ids:
                away[companion_id] = back
    return away


def _find_offer(db: Session, slot: int, start: datetime) -> Offer:
    offer = next((o for o in board(db, start) if o.slot == slot), None)
    if offer is None:
        raise ExpeditionError("That expedition isn't on today's board")
    return offer


def _fireteam(
    db: Session, offer: Offer, companion_ids: list[str], now: datetime
) -> tuple[list[Companion], list[BondInfo]]:
    # Checked against every rule; raises a message the app can show
    if not companion_ids:
        raise ExpeditionError("Pick at least one companion")
    if len(set(companion_ids)) != len(companion_ids):
        raise ExpeditionError("Each companion can only go once")
    if len(companion_ids) > offer.type.fireteam:
        raise ExpeditionError(f"A {offer.type.name.lower()} fits {offer.type.fireteam} at most")

    level, all_bonds, active = current_state(db)
    by_id = {c.id: c for c in get_companions()}
    away = away_until(db, now)
    team = []
    for companion_id in companion_ids:
        companion = by_id.get(companion_id)
        if companion is None:
            raise ExpeditionError(f"Unknown companion '{companion_id}'")
        if level < companion.unlock_level:
            raise ExpeditionError(f"{display_name(companion)} isn't unlocked yet")
        if active and active["companion_id"] == companion_id:
            raise ExpeditionError(
                f"{display_name(companion)} is with you - pick someone on the bench"
            )
        if companion_id in away:
            raise ExpeditionError(f"{display_name(companion)} is already on an expedition")
        team.append(companion)
    return team, [all_bonds[c.id] for c in team]


def preview(db: Session, slot: int, companion_ids: list[str], now: datetime | None = None) -> float:
    now = now or utcnow()
    offer = _find_offer(db, slot, day_start(now))
    team, team_bonds = _fireteam(db, offer, companion_ids, now)
    friends = team_friends(companion_ids, shared_trips(db, now))
    boosts = combine(carried_trinkets(db, offer.type, team, team_bonds))
    return success_chance(offer.type, team, team_bonds, friends, boosts)


def preview_breakdown(
    db: Session, slot: int, companion_ids: list[str], now: datetime | None = None
) -> list[dict]:
    # The same chance piece by piece (success_parts), for the send screen
    now = now or utcnow()
    offer = _find_offer(db, slot, day_start(now))
    team, team_bonds = _fireteam(db, offer, companion_ids, now)
    friends = team_friends(companion_ids, shared_trips(db, now))
    boosts = combine(carried_trinkets(db, offer.type, team, team_bonds))
    return [
        {"kind": kind, "amount": amount}
        for kind, amount in success_parts(offer.type, team, team_bonds, friends, boosts)
    ]


def preview_trinkets(
    db: Session, slot: int, companion_ids: list[str], now: datetime | None = None
) -> dict:
    now = now or utcnow()
    offer = _find_offer(db, slot, day_start(now))
    team, team_bonds = _fireteam(db, offer, companion_ids, now)
    carried = carried_trinkets(db, offer.type, team, team_bonds)
    boosts = combine(carried)
    return {
        "trinkets": [carried_view(c) for c in carried],
        "hours": trip_hours(offer.type, boosts),
        "loot_chance": loot_chance(offer.type, boosts),
    }


def preview_friends(
    db: Session, companion_ids: list[str], now: datetime | None = None
) -> list[dict]:
    trips = shared_trips(db, now or utcnow())
    return [friendship_view(f.pair, f.trips) for f in team_friends(companion_ids, trips)]


def send(
    db: Session, slot: int, companion_ids: list[str], now: datetime | None = None
) -> Expedition:
    now = now or utcnow()
    if _rules is None:
        raise ExpeditionError("Expeditions aren't set up")
    start = day_start(now)
    offer = _find_offer(db, slot, start)
    if db.query(Expedition).filter_by(day_start=start, slot=slot).first():
        raise ExpeditionError("That expedition has already been sent today")
    team, team_bonds = _fireteam(db, offer, companion_ids, now)

    # Decided now and stored, so tuning later never rewrites an expedition that's out
    friends = team_friends(companion_ids, shared_trips(db, now))
    carried = carried_trinkets(db, offer.type, team, team_bonds)
    boosts = combine(carried)
    chance = success_chance(offer.type, team, team_bonds, friends, boosts)
    seed = f"{start.isoformat()}#{slot}#{','.join(companion_ids)}"
    rng = random.Random(seed)
    success = rng.random() < chance
    report = write_report(rng, offer.type, offer.activity, team, success, friends,
                          carried, random.Random(f"{seed}#trinkets"))
    # Own random stream, so adding loot didn't change anyone's outcomes
    loot_rng = random.Random(f"{seed}#loot")
    loot = roll_loot(db, loot_rng, offer, team, success, boosts)
    if loot and _rules.report.found:
        finder = next(c for c in team if c.id == loot["finder"])
        report.append(loot_rng.choice(_rules.report.found).format(
            fireteam=_fireteam_name(team), activity=offer.activity,
            companion=display_name(finder),
        ))
    reward = offer.type.rewards.bond
    duration = timedelta(hours=trip_hours(offer.type, boosts))
    sent_at = now
    if load_config().instant_expeditions:
        # Backdate the trip instead of shortening it, so the duration and the run
        # speed-up math stay real
        sent_at = now - duration - timedelta(seconds=1)
    expedition = Expedition(
        day_start=start,
        slot=slot,
        content_id=offer.content_id,
        kind=offer.type.kind,
        companion_ids=list(companion_ids),
        sent_at=sent_at,
        base_returns_at=sent_at + duration,
        chance=chance,
        success=success,
        bond_xp=reward if success else round(reward * _rules.failure_bond),
        report=report,
        loot=loot,
    )
    db.add(expedition)
    db.flush()
    return expedition


def reopen_board(db: Session, now: datetime | None = None) -> int:
    # For testing: makes today's offers sendable again. Today's sent expeditions are
    # relabelled as an earlier day's rather than deleted, so their reports, Bond and
    # friendships stay.
    start = day_start(now or utcnow())
    today = db.query(Expedition).filter_by(day_start=start).all()
    if not today:
        return 0
    slots = {e.slot for e in today}
    back = 1
    while db.query(Expedition).filter(
        Expedition.day_start == start - timedelta(days=back), Expedition.slot.in_(slots)
    ).first():
        back += 1
    for expedition in today:
        expedition.day_start = start - timedelta(days=back)
    db.flush()
    return len(today)


def _since_top_drop(db: Session) -> int:
    # Expeditions since the last top-rarity drop (bad-luck protection)
    top = top_rarity()
    count = 0
    for (loot,) in db.query(Expedition.loot).order_by(Expedition.sent_at.desc()):
        if loot and loot.get("rarity") == top:
            break
        count += 1
    return count


def roll_loot(
    db: Session, rng: random.Random, offer: Offer, team: list[Companion], success: bool,
    boosts: Boosts | None = None,
) -> dict | None:
    # One roll for the whole fireteam: whether they found something, which trinket,
    # and who found it (specialists are likelier)
    loot_def = offer.type.rewards.loot
    if loot_def is None:
        return None
    boosts = boosts or Boosts()
    rules = _rules.loot
    chance = loot_chance(offer.type, boosts) * (1 if success else rules.failure_chance)
    if rng.random() >= chance:
        return None
    specialists = [c.id for c in team if has_specialty(c, offer.type)]
    trinket = roll_trinket(
        rng,
        kind=offer.type.kind,
        content_id=offer.content_id,
        rarity_boost=loot_def.rarity_boost * (
            1 + rules.specialist_boost * len(specialists) + boosts.rarity_boost
        ),
        top_tier_bonus=1 + rules.pity_step * _since_top_drop(db),
    )
    if trinket is None:
        return None
    finder = rng.choices(team, weights=[2 if c.id in specialists else 1 for c in team])[0]
    return {"trinket_id": trinket.id, "rarity": trinket.rarity, "finder": finder.id}


def collect(db: Session, expedition_id: int, now: datetime | None = None) -> Expedition:
    # Bond counts from the moment it's collected (see bond.py)
    now = now or utcnow()
    expedition = db.get(Expedition, expedition_id)
    if expedition is None:
        raise ExpeditionError("No such expedition")
    if expedition.collected_at is not None:
        raise ExpeditionError("Already collected")
    back, _ = returns_at(expedition, tracked_run_times(db))
    if back > now:
        raise ExpeditionError("They're not back yet")
    expedition.collected_at = now
    db.flush()
    return expedition


def _offer_view(offer: Offer, sent: bool) -> dict:
    t = offer.type
    return {
        "slot": offer.slot,
        "content_id": offer.content_id,
        "activity": offer.activity,
        "location": offer.location,
        "kind": t.kind,
        "type_name": t.name,
        "fireteam": t.fireteam,
        "hours": t.hours,
        "base_success": t.base_success,
        "bond_xp": t.rewards.bond,
        "loot_chance": t.rewards.loot.chance if t.rewards.loot else 0,
        "specialists": [c.id for c in get_companions() if has_specialty(c, t)],
        "sent": sent,
    }


def _loot_view(expedition: Expedition) -> dict | None:
    # Back home, the rarity shows (as an engram's color) and who found it; the trinket
    # itself is revealed when the report is collected
    loot = expedition.loot
    if not loot:
        return None
    finder = display_names().get(loot["finder"], loot["finder"])
    trinket = trinket_by_id(loot["trinket_id"]) if expedition.collected_at else None
    return {
        **rarity_view(loot["rarity"]),
        "finder": finder,
        "trinket": trinket_view(trinket) if trinket else None,
    }


def expedition_view(db: Session, expedition: Expedition, run_times: list[datetime],
                    now: datetime) -> dict:
    back, runs = returns_at(expedition, run_times)
    content = db.get(Content, expedition.content_id)
    t = _rules.type_for(expedition.kind)
    returned = back <= now
    return {
        "id": expedition.id,
        "content_id": expedition.content_id,
        "activity": content.name if content else expedition.content_id,
        "kind": expedition.kind,
        "type_name": t.name if t else expedition.kind,
        "companion_ids": expedition.companion_ids,
        "sent_at": expedition.sent_at,
        "returns_at": back,
        "base_returns_at": expedition.base_returns_at,
        "runs_counted": runs,
        "chance": expedition.chance,
        "status": "collected" if expedition.collected_at else ("returned" if returned else "away"),
        # Secret until they're back
        "success": expedition.success if returned else None,
        "bond_xp": expedition.bond_xp if returned else None,
        "report": expedition.report if returned else None,
        "loot": _loot_view(expedition) if returned else None,
    }


def expeditions_view(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    start = day_start(now)
    if _rules is None:
        return {"day_start": start, "day_end": start + timedelta(days=1), "offers": [],
                "expeditions": [], "friendships": []}
    sent_slots = {e.slot for e in db.query(Expedition).filter_by(day_start=start)}
    run_times = tracked_run_times(db)
    out = (
        db.query(Expedition)
        .filter(Expedition.collected_at.is_(None))
        .order_by(Expedition.sent_at)
    )
    return {
        "day_start": start,
        "day_end": start + timedelta(days=1),
        "offers": [_offer_view(o, o.slot in sent_slots) for o in board(db, start)],
        # Out or back-and-waiting; collected ones drop off
        "expeditions": [expedition_view(db, e, run_times, now) for e in out],
        "friendships": friendships_view(shared_trips(db, now)),
    }
