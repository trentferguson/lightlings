from __future__ import annotations

import logging
import random
import string
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import combinations
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import or_
from sqlalchemy.orm import Session

from .bond import BondInfo, get_bond_rules, max_bond_level, player_zone, run_awards
from .bounties import week_start
from .catalog import get_content_dir
from .companion_state import current_state
from .companions import Companion, display_name, display_names, get_companions
from .config import load_config
from .db import Completion, Content, Expedition, Goal, utcnow
from .progress import current_level
from .trinkets import (
    ABILITY_EFFECTS,
    ECHOABLE,
    Trinket,
    TripContext,
    ability_view,
    display_for,
    found_trinkets,
    get_rarities,
    owned_trinkets,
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
    specialty: float
    # Only this many specialists and friend pairs count, so a big fireteam can't stack them
    max_specialists: int = 2
    max_friend_pairs: int = 2
    # A companion's share of the fireteam bonus at Bond 1, rising to all of it at max Bond
    bond_weight_min: float = 0.5
    cap: float

    @model_validator(mode="after")
    def _sane(self) -> SuccessDef:
        if not 0 <= self.bond_weight_min <= 1:
            raise ValueError("success.bond_weight_min must be between 0 and 1")
        return self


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
    # The bonus for a team of each size, index 0 = one companion; scaled by the team's Bond
    fireteam_bonus: list[float]
    # Bond categories (bond.yaml) to match against companion specialties
    categories: list[str] = []
    rewards: RewardsDef
    # Override the top-level success.cap and failure_bond for this type
    cap: float | None = None
    failure_bond: float | None = None

    @model_validator(mode="after")
    def _sane(self) -> TypeDef:
        if self.fireteam < 1:
            raise ValueError(f"{self.kind}: fireteam must be at least 1")
        if self.hours <= 0:
            raise ValueError(f"{self.kind}: hours must be above 0")
        if not 0 < self.base_success <= 1:
            raise ValueError(f"{self.kind}: base_success must be between 0 and 1")
        if len(self.fireteam_bonus) != self.fireteam:
            raise ValueError(
                f"{self.kind}: fireteam_bonus needs one value per team size "
                f"({self.fireteam}), got {len(self.fireteam_bonus)}"
            )
        if any(not 0 <= b <= 1 for b in self.fireteam_bonus):
            raise ValueError(f"{self.kind}: fireteam_bonus values must be between 0 and 1")
        if self.fireteam_bonus != sorted(self.fireteam_bonus):
            raise ValueError(f"{self.kind}: fireteam_bonus can't go down as the team grows")
        for name in ("cap", "failure_bond"):
            value = getattr(self, name)
            if value is not None and not 0 <= value <= 1:
                raise ValueError(f"{self.kind}: {name} must be between 0 and 1")
        return self


REPORT_PLACEHOLDERS: dict[str, set[str]] = {
    "start": {"fireteam", "activity"},
    "specialty": {"fireteam", "activity", "companion"},
    "alone": {"fireteam", "activity"},
    "success": {"fireteam", "activity"},
    "failure": {"fireteam", "activity"},
    "found": {"fireteam", "activity", "companion"},
    "trinket": {"fireteam", "activity", "companion", "trinket"},
    # A rewind trinket turned a wipe into a clear: {companion} carried {trinket}
    "rewind": {"fireteam", "activity", "companion", "trinket"},
    # An echo trinket ({echo}, carried by {companion}) repeated {trinket}
    "echo": {"fireteam", "activity", "companion", "trinket", "echo"},
}


def _placeholders(line: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(line) if f is not None}


def _check_placeholders(line: str, allowed: set[str], section: str) -> None:
    # A typo like {activty} fails at startup, not inside a report
    unknown = _placeholders(line) - allowed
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
    rewind: list[str] = []
    echo: list[str] = []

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


# Raid encounter lines can also name a random companion on the fireteam
ENCOUNTER_PLACEHOLDERS = {"encounter", "companion", "other", "fireteam", "activity"}


class EncounterDef(BaseModel):
    name: str
    # How likely a wipe lands here, relative to the raid's other encounters
    difficulty: float = 1
    boss: bool = False
    # Hand-written lines, used instead of the shared raid ones
    cleared: list[str] = []
    wiped: list[str] = []

    @model_validator(mode="after")
    def _sane(self) -> EncounterDef:
        if self.difficulty <= 0:
            raise ValueError(f"encounter '{self.name}': difficulty must be above 0")
        for line in self.cleared + self.wiped:
            _check_placeholders(line, ENCOUNTER_PLACEHOLDERS, f"encounter '{self.name}'")
        return self


class RaidDef(BaseModel):
    # Our own raids, not D2's: expedition-only, so there's no catalog content behind them
    id: str
    name: str
    location: str | None = None
    # Bond categories whose specialists count this time (instead of the type's categories)
    favors: list[str] = []
    encounters: list[EncounterDef]

    @model_validator(mode="after")
    def _sane(self) -> RaidDef:
        if not self.encounters:
            raise ValueError(f"raid '{self.id}' needs at least one encounter")
        # The report only shows the line of the encounter that decided it
        early = [e.name for e in self.encounters[:-1] if e.cleared]
        if early:
            raise ValueError(f"raid '{self.id}': only the last encounter can have `cleared` "
                             f"lines, they'd never show ({', '.join(early)})")
        return self


class RaidRulesDef(BaseModel):
    unlock_level: int = 1
    # A wipe pays the type's failure_bond plus this share for every encounter cleared first
    bond_per_encounter: float = 0
    type: TypeDef
    # Shared encounter lines, for encounters without their own
    cleared: list[str]
    wiped: list[str]

    @model_validator(mode="after")
    def _sane(self) -> RaidRulesDef:
        for section in ("cleared", "wiped"):
            # A companion raiding alone has nobody to be {other}
            if all("other" in _placeholders(line) for line in getattr(self, section)):
                raise ValueError(f"raid needs at least one `{section}` line without {{other}}")
        for line in self.cleared + self.wiped:
            _check_placeholders(line, ENCOUNTER_PLACEHOLDERS, "raid")
        return self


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
    raid: RaidRulesDef | None = None
    raids: list[RaidDef] = []

    @field_validator("types")
    @classmethod
    def _unique_kinds(cls, types: list[TypeDef]) -> list[TypeDef]:
        kinds = [t.kind for t in types]
        if len(kinds) != len(set(kinds)):
            raise ValueError("each kind can only appear once in types")
        return types

    @model_validator(mode="after")
    def _raids_sane(self) -> ExpeditionRules:
        if self.raids and self.raid is None:
            raise ValueError("raids need the `raid:` rules (its type, lines and unlock level)")
        if self.raid and self.type_for(self.raid.type.kind, raids=False):
            raise ValueError(f"'{self.raid.type.kind}' is the raid kind - it can't be in types too")
        ids = [r.id for r in self.raids]
        if len(ids) != len(set(ids)):
            raise ValueError("each raid id can only appear once")
        return self

    def type_for(self, kind: str, raids: bool = True) -> TypeDef | None:
        if raids and self.raid and kind == self.raid.type.kind:
            return self.raid.type
        return next((t for t in self.types if t.kind == kind), None)

    def raid_by_id(self, raid_id: str) -> RaidDef | None:
        return next((r for r in self.raids if r.id == raid_id), None)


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
    if _rules.raids:
        logger.info("Raids loaded: %s", ", ".join(r.id for r in _rules.raids))
    _check_categories(_rules)
    _check_pairs(_rules)
    return _rules


def expedition_sources(rules: ExpeditionRules | None) -> set[str]:
    # What a trinket's `sources` may name besides catalog content: expedition kinds,
    # and raids (which aren't in the catalog)
    if rules is None:
        return set()
    sources = {t.kind for t in rules.types} | {r.id for r in rules.raids}
    if rules.raid:
        sources.add(rules.raid.type.kind)
    return sources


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
    named = [(f"Expedition type '{t.kind}'", t.categories) for t in rules.types]
    named += [(f"Raid '{r.id}' favors", r.favors) for r in rules.raids]
    for what, categories in named:
        unknown = set(categories) - known
        if unknown:
            logger.warning(
                "%s names unknown Bond categories %s - no specialty will match them",
                what, sorted(unknown),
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
    raid: RaidDef | None = None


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


# Raids: one a Destiny week, in a slot of its own beside the daily board. Stored like any
# expedition, with day_start = the week's reset - so the (day_start, slot) constraint
# allows one a week.
RAID_SLOT = 100
# Any Tuesday reset: weeks are counted from it to pick the raid
_FIRST_WEEK = datetime(2020, 1, 7, 17, 0)


def weekly_raid(week: datetime) -> RaidDef | None:
    # Every raid in turn, in a fixed shuffled order, so one never comes twice in a row
    raids = list(_rules.raids) if _rules else []
    if not raids:
        return None
    random.Random("raids").shuffle(raids)
    return raids[((week - _FIRST_WEEK) // timedelta(days=7)) % len(raids)]


def raid_offer(week: datetime) -> Offer | None:
    raid = weekly_raid(week)
    if raid is None:
        return None
    # The raid's favors are its categories, so everything that checks a type's
    # specialties (odds, report, loot) works unchanged
    raid_type = _rules.raid.type.model_copy(update={"categories": raid.favors})
    return Offer(slot=RAID_SLOT, content_id=raid.id, activity=raid.name,
                 location=raid.location, type=raid_type, raid=raid)


def _open_raid(db: Session, start: datetime) -> Offer:
    offer = raid_offer(week_start(start)) if _rules and _rules.raid else None
    if offer is None:
        raise ExpeditionError("There's no raid this week")
    if current_level(db).level < _rules.raid.unlock_level:
        raise ExpeditionError(f"Raids unlock at level {_rules.raid.unlock_level}")
    return offer


def play_raid(
    rng: random.Random, raid: RaidDef, team: list[Companion], activity: str, success: bool,
) -> dict:
    # One success roll decides the raid (it's what the odds promise); a wipe then picks
    # where, weighted by difficulty, and nothing after it happens
    rules = _rules.raid
    encounters = raid.encounters
    wipe_at = None if success else rng.choices(
        range(len(encounters)), weights=[e.difficulty for e in encounters])[0]
    reached = encounters if wipe_at is None else encounters[: wipe_at + 1]
    values = {"fireteam": _fireteam_name(team), "activity": activity}
    played = []
    for i, encounter in enumerate(reached):
        wiped = i == wipe_at
        line = None
        # Only the encounter that decided it (the wipe, or the last one on a clear) gets a line
        if i == len(reached) - 1:
            own, shared = ((encounter.wiped, rules.wiped) if wiped
                           else (encounter.cleared, rules.cleared))
            pool = own or shared
            if len(team) < 2:
                solo = [line for line in pool if "other" not in _placeholders(line)]
                pool = solo or [s for s in shared if "other" not in _placeholders(s)]
            names = [display_name(c) for c in rng.sample(team, min(2, len(team)))]
            line = rng.choice(pool).format(
                **values, encounter=encounter.name, companion=names[0], other=names[-1])
        played.append({
            "name": encounter.name,
            "boss": encounter.boss,
            "result": "wiped" if wiped else "cleared",
            # Just for the report: wipes before they gave up, or tries it took
            "attempts": rng.randint(1, 3) if wiped else rng.choice((1, 1, 2)),
            "line": line,
        })
    cleared = len(reached) - (wipe_at is not None)
    return {"total": len(encounters), "cleared": cleared, "encounters": played}


def payout(offer: Offer, success: bool, raid: dict | None = None) -> int:
    reward = offer.type.rewards.bond
    if success:
        return reward
    share = failure_share(offer.type)
    if raid is not None:
        # The further they got, the more a wipe pays
        share += _rules.raid.bond_per_encounter * raid["cleared"]
    return round(reward * min(1.0, share))


def has_specialty(companion: Companion, expedition_type: TypeDef) -> bool:
    # "any" is the all-rounder (the Chicken): it counts on every expedition
    if companion.specialty == "any":
        return True
    return bool(set(companion.specialty) & set(expedition_type.categories))


def counts_as_specialist(
    companion: Companion, expedition_type: TypeDef, boosts: Boosts | None = None
) -> bool:
    # Its own specialty, or an honorary_specialist trinket it carries
    return has_specialty(companion, expedition_type) or (
        boosts is not None and companion.id in boosts.honorary
    )


def _with_bracelets(friends: list[Friends], bracelets: frozenset[str]) -> list[Friends]:
    # friendship_bracelet: pairs that include the carrier count one tier higher (strangers
    # as the first tier). Only for the odds - lines and celebrations use the real tier.
    tiers = _rules.friendship.tiers if _rules else []
    if not bracelets or not tiers:
        return friends
    out = []
    for f in friends:
        if bracelets & set(f.pair):
            i = tiers.index(f.tier) + 1 if f.tier else 0
            f = Friends(f.pair, f.trips, tiers[min(i, len(tiers) - 1)])
        out.append(f)
    return out


def success_parts(
    expedition_type: TypeDef, team: list[Companion], team_bonds: list[BondInfo],
    friends: list[Friends] | None = None, boosts: Boosts | None = None,
) -> list[tuple[str, float]]:
    # The success chance piece by piece: (kind, amount). The chance is the sum of these,
    # so what the app shows can't drift from what's rolled. Going over the cap adds a
    # negative "cap" piece. A new bonus goes here or it's missing from both.
    s = _rules.success
    curve = expedition_type.fireteam_bonus
    # Average weight, so the order you pick in never matters
    weight = sum(bond_weight(b) for b in team_bonds) / len(team_bonds)
    specialists = sum(counts_as_specialist(c, expedition_type, boosts) for c in team)
    friends = _with_bracelets(friends or [], boosts.bracelets if boosts else frozenset())
    parts = [
        ("base", expedition_type.base_success),
        ("fireteam", curve[min(len(team), len(curve)) - 1] * weight),
        ("specialty", s.specialty * min(specialists, s.max_specialists)),
        ("friends", sum(f.tier.success for f in counted_friends(friends))),
        ("trinkets", boosts.success if boosts else 0),
    ]
    cap = expedition_type.cap if expedition_type.cap is not None else s.cap
    total = sum(amount for _kind, amount in parts)
    if total > cap:
        parts.append(("cap", cap - total))
        total = cap
    if boosts and boosts.second_chance:
        # Rewind: a failed roll (1 - p) gets a second try at p x second_chance. Still one
        # chance, rolled once at send; the cap holds.
        parts.append(("rewind", min((1 - total) * total * boosts.second_chance, cap - total)))
    return [(kind, round(amount, 4)) for kind, amount in parts if kind == "base" or amount]


def bond_weight(bond: BondInfo) -> float:
    # Best level ever, so prestiging never makes a companion worse at expeditions
    low = _rules.success.bond_weight_min
    top = max_bond_level()
    if top <= 1:
        return 1.0
    return low + (1 - low) * (min(bond.best_level, top) - 1) / (top - 1)


def counted_friends(friends: list[Friends]) -> list[Friends]:
    # The pairs whose bonus counts: the strongest few, so six companions' 15 pairs can't stack
    tiered = [f for f in friends if f.tier]
    tiered.sort(key=lambda f: (-f.tier.success, -f.trips, f.pair))
    return tiered[: _rules.success.max_friend_pairs]


def failure_share(expedition_type: TypeDef) -> float:
    if expedition_type.failure_bond is not None:
        return expedition_type.failure_bond
    return _rules.failure_bond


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
    # Its conditions hold on this trip; inactive ones are only shown (dimmed)
    active: bool = True
    # The value on this trip (grown, if it stacks)
    amount: Any = None

    @property
    def value(self) -> Any:
        return self.trinket.ability.value if self.amount is None else self.amount


@dataclass(frozen=True)
class Boosts:
    success: float = 0
    loot_chance: float = 1
    rarity_boost: float = 0
    # Share of the trip left after `faster` abilities
    time: float = 1
    # A wipe's drop-chance multiplier (salvage); None = loot.failure_chance
    salvage: float | None = None
    rarity_floor: str | None = None
    new_stock: bool = False
    # Companions who count as specialists / whose pairs count a tier higher
    honorary: frozenset[str] = frozenset()
    bracelets: frozenset[str] = frozenset()
    # Multiplies run_speedup_minutes (comms_relay)
    speedup: float = 1
    # Rewind: a failed roll's second try, as a share of the odds; who carries it and what
    second_chance: float = 0
    rewind_by: tuple[str, str] | None = None
    # Echo: (carrier, echo trinket, the trinket it repeated)
    echo: tuple[str, str, str] | None = None


def last_collected_wiped(db: Session, now: datetime) -> bool:
    last = (db.query(Expedition.success)
            .filter(Expedition.collected_at.isnot(None), Expedition.collected_at <= now)
            .order_by(Expedition.collected_at.desc(), Expedition.id.desc())
            .first())
    return last is not None and not last[0]


def carried_trinkets(
    db: Session, expedition_type: TypeDef, team: list[Companion], team_bonds: list[BondInfo],
    friends: list[Friends] | None = None, now: datetime | None = None,
) -> list[Carried]:
    # Every ability-bearing trinket the fireteam displays, active or not (the send
    # screen shows the inactive ones dimmed, with what they're waiting for)
    now = now or utcnow()
    owned = owned_trinkets(db)
    wiped = last_collected_wiped(db, now)
    local = now.replace(tzinfo=UTC).astimezone(player_zone())
    befriended = {c for f in friends or [] if f.tier for c in f.pair}
    carried: dict[str, Carried] = {}
    for companion, bond in zip(team, team_bonds, strict=True):
        ctx = TripContext(
            team_size=len(team),
            specialist=has_specialty(companion, expedition_type),
            with_friend=companion.id in befriended,
            carrier_bond=bond.best_level,
            after_wipe=wiped,
            local_time=local,
        )
        for trinket_id in display_for(companion.id, bond, owned).values():
            trinket = trinket_by_id(trinket_id) if trinket_id else None
            if trinket is None or trinket.ability is None:
                continue
            ability = trinket.ability
            if not ability.applies(expedition_type.kind):
                continue
            active = ability.applies(expedition_type.kind, ctx)
            mine = Carried(companion, trinket, active, ability.amount(ctx) if active else None)
            # Two companions can show the same trinket; it only works once, for
            # whoever it works best for
            other = carried.get(trinket.id)
            if other is None or (mine.active, _rank(mine)) > (other.active, _rank(other)):
                carried[trinket.id] = mine
    return list(carried.values())


def _rank(c: Carried) -> float:
    return c.value if isinstance(c.value, int | float) and not isinstance(c.value, bool) else 0


def _echo_target(carried: list[Carried]) -> Carried | None:
    # The strongest other trinket an echo can repeat: the rarest, then the one closest to
    # the top of its rarity's range (so +8% beats +6%, and a loot x1.35 beats x1.25)
    tiers = list(get_rarities())

    def strength(c: Carried) -> tuple[int, float]:
        ranges = ABILITY_EFFECTS.get(c.trinket.ability.effect_kind, {})
        high = ranges.get(c.trinket.rarity, (0, 1))[1]
        kind = c.trinket.ability.effect_kind
        share = (c.value - 1) / (high - 1) if kind == "loot_chance" and high > 1 else (
            c.value / high if high else 0)
        rank = tiers.index(c.trinket.rarity) if c.trinket.rarity in tiers else 0
        return rank, share

    pool = [c for c in carried
            if c.active and c.trinket.ability.effect_kind in ECHOABLE]
    return max(pool, key=strength, default=None)


def combine(carried: list[Carried]) -> Boosts:
    # Success and rarity add up; drop chance and trip length multiply, so several
    # `faster` trinkets can never make a trip instant. Of the rest, the best one counts.
    # An echo repeats the strongest other trinket, so that one is counted twice.
    success, loot_chance, rarity_boost, time = 0.0, 1.0, 0.0, 1.0
    salvage, floor, new_stock, speedup = None, None, False, 1.0
    second_chance, rewind_by, echo = 0.0, None, None
    honorary, bracelets = set(), set()
    tiers = list(get_rarities())
    echoer = next((c for c in carried
                   if c.active and c.trinket.ability.effect_kind == "echo"), None)
    target = _echo_target(carried) if echoer else None
    if echoer and target:
        echo = (echoer.companion.id, echoer.trinket.id, target.trinket.id)
    for c in carried + ([target] if target else []):
        if not c.active:
            continue
        kind, value = c.trinket.ability.effect_kind, c.value
        if kind == "success":
            success += value
        elif kind == "loot_chance":
            loot_chance *= value
        elif kind == "rarity_boost":
            rarity_boost += value
        elif kind == "faster":
            time *= 1 - value
        elif kind == "second_chance" and value > second_chance:
            second_chance, rewind_by = value, (c.companion.id, c.trinket.id)
        elif kind == "salvage":
            salvage = max(salvage or 0, value)
        elif kind == "comms_relay":
            speedup = max(speedup, value)
        elif kind == "new_stock":
            new_stock = True
        elif kind == "honorary_specialist":
            honorary.add(c.companion.id)
        elif kind == "friendship_bracelet":
            bracelets.add(c.companion.id)
        elif kind == "rarity_floor" and value in tiers and (
            floor is None or tiers.index(value) > tiers.index(floor)
        ):
            floor = value
    return Boosts(round(success, 4), round(loot_chance, 4), round(rarity_boost, 4),
                  round(time, 4), salvage, floor, new_stock, frozenset(honorary),
                  frozenset(bracelets), speedup, second_chance, rewind_by, echo)


@dataclass(frozen=True)
class Trip:
    # What a fireteam brings, as of sending: friendships, trinkets and what they add
    friends: list[Friends]
    carried: list[Carried]
    boosts: Boosts


def trip_for(
    db: Session, expedition_type: TypeDef, team: list[Companion], team_bonds: list[BondInfo],
    now: datetime, trips: Counter[Pair] | None = None,
) -> Trip:
    trips = shared_trips(db, now) if trips is None else trips
    friends = team_friends([c.id for c in team], trips)
    carried = carried_trinkets(db, expedition_type, team, team_bonds, friends, now)
    boosts = combine(carried)
    # An echo with nothing to repeat does nothing - show it dimmed, like a condition
    # that doesn't hold
    carried = [
        Carried(c.companion, c.trinket, False)
        if c.active and c.trinket.ability.effect_kind == "echo" and boosts.echo is None else c
        for c in carried
    ]
    return Trip(friends, carried, boosts)


def trip_hours(expedition_type: TypeDef, boosts: Boosts) -> float:
    return round(expedition_type.hours * boosts.time, 2)


def loot_chance(expedition_type: TypeDef, boosts: Boosts) -> float:
    # Chance of a trinket on success (a wipe multiplies it by failure_chance)
    loot_def = expedition_type.rewards.loot
    return min(1.0, loot_def.chance * boosts.loot_chance) if loot_def else 0.0


def carried_view(c: Carried, boosts: Boosts | None = None) -> dict:
    t = c.trinket
    # What it adds on this trip ("+6%" for a stacking one with three teammates)
    label = t.ability.label_for(c.value) if c.active else t.ability.value_label()
    if c.active and boosts and boosts.echo and boosts.echo[1] == t.id:
        echoed = trinket_by_id(boosts.echo[2])
        label = f"Echoes {echoed.name}" if echoed else label
    return {
        "companion_id": c.companion.id,
        "trinket_id": t.id,
        "name": t.name,
        **rarity_view(t.rarity),
        "ability": ability_view(t.ability),
        "active": c.active,
        "value_label": label,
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
    raid: dict | None = None, boosts: Boosts | None = None, rewound: bool = False,
) -> list[str]:
    report = _rules.report
    values = {"fireteam": _fireteam_name(team), "activity": activity}
    # A raid's sprites already say who went, and its encounters carry the ending
    lines = [] if raid is not None else [rng.choice(report.start).format(**values)]
    specialists = [c for c in team if counts_as_specialist(c, expedition_type, boosts)]
    if specialists and report.specialty:
        star = rng.choice(specialists)
        lines.append(
            rng.choice(report.specialty).format(**values, companion=display_name(star))
        )
    elif len(team) == 1 and report.alone:
        lines.append(rng.choice(report.alone).format(**values))
    # Only trinkets that did something get a line
    carried = [c for c in carried or [] if c.active]
    if carried and report.trinket:
        # Own random stream, so carrying a trinket doesn't reshuffle the rest of the report
        trinket_rng = trinket_rng or rng
        pick = trinket_rng.choice(carried)
        lines.append(trinket_rng.choice(report.trinket).format(
            **values, companion=display_name(pick.companion), trinket=pick.trinket.name,
        ))
    by_id = {c.id: c for c in team}
    # Own random stream (like the trinket line), so these never reshuffle the rest
    extra_rng = random.Random(f"{activity}#{','.join(by_id)}#extra")
    if boosts and boosts.echo and report.echo:
        carrier, echo_id, echoed_id = boosts.echo
        echo, echoed = trinket_by_id(echo_id), trinket_by_id(echoed_id)
        if echo and echoed and carrier in by_id:
            lines.append(extra_rng.choice(report.echo).format(
                **values, companion=display_name(by_id[carrier]), echo=echo.name,
                trinket=echoed.name,
            ))
    friend_line = _friend_line(rng, team, friends or [], values)
    if friend_line:
        lines.append(friend_line)
    if rewound and boosts and boosts.rewind_by and report.rewind:
        carrier, trinket_id = boosts.rewind_by
        trinket = trinket_by_id(trinket_id)
        if trinket and carrier in by_id:
            lines.append(extra_rng.choice(report.rewind).format(
                **values, companion=display_name(by_id[carrier]), trinket=trinket.name,
            ))
    if raid is None:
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
    per_run = rules.run_speedup_minutes * (expedition.speedup or 1)
    cut = min(timedelta(minutes=per_run * runs), duration * rules.max_speedup)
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
    if slot == RAID_SLOT:
        return _open_raid(db, start)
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
    trip = trip_for(db, offer.type, team, team_bonds, now)
    return success_chance(offer.type, team, team_bonds, trip.friends, trip.boosts)


def preview_breakdown(
    db: Session, slot: int, companion_ids: list[str], now: datetime | None = None
) -> list[dict]:
    # The same chance piece by piece (success_parts), for the send screen
    now = now or utcnow()
    offer = _find_offer(db, slot, day_start(now))
    team, team_bonds = _fireteam(db, offer, companion_ids, now)
    trip = trip_for(db, offer.type, team, team_bonds, now)
    # The fireteam piece says whose Bond scaled it ("+25% fireteam (avg Bond 6)")
    avg_bond = round(sum(b.best_level for b in team_bonds) / len(team_bonds), 1)
    return [
        {"kind": kind, "amount": amount, **({"avg_bond": avg_bond} if kind == "fireteam" else {})}
        for kind, amount in success_parts(offer.type, team, team_bonds, trip.friends, trip.boosts)
    ]


def preview_trinkets(
    db: Session, slot: int, companion_ids: list[str], now: datetime | None = None
) -> dict:
    now = now or utcnow()
    offer = _find_offer(db, slot, day_start(now))
    team, team_bonds = _fireteam(db, offer, companion_ids, now)
    trip = trip_for(db, offer.type, team, team_bonds, now)
    return {
        "trinkets": [carried_view(c, trip.boosts) for c in trip.carried],
        "hours": trip_hours(offer.type, trip.boosts),
        "loot_chance": loot_chance(offer.type, trip.boosts),
    }


def preview_friends(
    db: Session, companion_ids: list[str], now: datetime | None = None
) -> list[dict]:
    trips = shared_trips(db, now or utcnow())
    friends = team_friends(companion_ids, trips)
    counted = {f.pair for f in counted_friends(friends)}
    return [
        {**friendship_view(f.pair, f.trips), "counts": f.pair in counted} for f in friends
    ]


def send(
    db: Session, slot: int, companion_ids: list[str], now: datetime | None = None
) -> Expedition:
    now = now or utcnow()
    if _rules is None:
        raise ExpeditionError("Expeditions aren't set up")
    start = day_start(now)
    offer = _find_offer(db, slot, start)
    # A raid's offer lasts the week, the board's a day
    period = week_start(now) if offer.raid else start
    if db.query(Expedition).filter_by(day_start=period, slot=slot).first():
        raise ExpeditionError("This week's raid has already been sent" if offer.raid
                              else "That expedition has already been sent today")
    team, team_bonds = _fireteam(db, offer, companion_ids, now)

    # Decided now and stored, so tuning later never rewrites an expedition that's out
    trip = trip_for(db, offer.type, team, team_bonds, now)
    friends, carried, boosts = trip.friends, trip.carried, trip.boosts
    parts = success_parts(offer.type, team, team_bonds, friends, boosts)
    chance = round(sum(amount for _kind, amount in parts), 4)
    seed = f"{period.isoformat()}#{slot}#{','.join(companion_ids)}"
    rng = random.Random(seed)
    # One roll: a result in the rewind slice is a wipe that the rewind turned into a clear
    roll = rng.random()
    success = roll < chance
    rewound = success and roll >= chance - dict(parts).get("rewind", 0)
    raid = (play_raid(random.Random(f"{seed}#raid"), offer.raid, team, offer.activity, success)
            if offer.raid else None)
    report = write_report(rng, offer.type, offer.activity, team, success, friends,
                          carried, random.Random(f"{seed}#trinkets"), raid, boosts, rewound)
    # Own random stream, so adding loot didn't change anyone's outcomes
    loot_rng = random.Random(f"{seed}#loot")
    loot = roll_loot(db, loot_rng, offer, team, success, boosts)
    if loot and _rules.report.found:
        finder = next(c for c in team if c.id == loot["finder"])
        report.append(loot_rng.choice(_rules.report.found).format(
            fireteam=_fireteam_name(team), activity=offer.activity,
            companion=display_name(finder),
        ))
    duration = timedelta(hours=trip_hours(offer.type, boosts))
    sent_at = now
    if load_config().instant_expeditions:
        # Backdate the trip instead of shortening it, so the duration and the run
        # speed-up math stay real
        sent_at = now - duration - timedelta(seconds=1)
    expedition = Expedition(
        day_start=period,
        slot=slot,
        content_id=offer.content_id,
        kind=offer.type.kind,
        companion_ids=list(companion_ids),
        sent_at=sent_at,
        base_returns_at=sent_at + duration,
        chance=chance,
        success=success,
        bond_xp=payout(offer, success, raid),
        report=report,
        loot=loot,
        raid=raid,
        speedup=boosts.speedup if boosts.speedup != 1 else None,
    )
    db.add(expedition)
    db.flush()
    return expedition


def reopen_board(db: Session, now: datetime | None = None) -> int:
    # For testing: makes today's offers sendable again. Today's sent expeditions are
    # relabelled as an earlier day's rather than deleted, so their reports, Bond and
    # friendships stay. This week's raid is reopened the same way.
    now = now or utcnow()
    start = day_start(now)
    today = (db.query(Expedition)
             .filter(Expedition.day_start == start, Expedition.slot != RAID_SLOT).all())
    if today:
        slots = {e.slot for e in today}
        back = 1
        while db.query(Expedition).filter(
            Expedition.day_start == start - timedelta(days=back), Expedition.slot.in_(slots)
        ).first():
            back += 1
        for expedition in today:
            expedition.day_start = start - timedelta(days=back)
    week = week_start(now)
    raid = db.query(Expedition).filter_by(day_start=week, slot=RAID_SLOT).first()
    if raid:
        back = 1
        while db.query(Expedition).filter_by(
            day_start=week - timedelta(weeks=back), slot=RAID_SLOT
        ).first():
            back += 1
        raid.day_start = week - timedelta(weeks=back)
    db.flush()
    return len(today) + (raid is not None)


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
    # Raids only drop on a full clear, to keep raid trinkets special
    if loot_def is None or (offer.raid and not success):
        return None
    boosts = boosts or Boosts()
    rules = _rules.loot
    on_wipe = rules.failure_chance if boosts.salvage is None else max(
        rules.failure_chance, boosts.salvage)
    chance = loot_chance(offer.type, boosts) * (1 if success else on_wipe)
    if rng.random() >= chance:
        return None
    specialists = [c.id for c in team if counts_as_specialist(c, offer.type, boosts)]
    trinket = roll_trinket(
        rng,
        kind=offer.type.kind,
        content_id=offer.content_id,
        rarity_boost=loot_def.rarity_boost * (
            1 + rules.specialist_boost * len(specialists) + boosts.rarity_boost
        ),
        top_tier_bonus=1 + rules.pity_step * _since_top_drop(db),
        floor=boosts.rarity_floor,
        owned=set(found_trinkets(db)) if boosts.new_stock else None,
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
        "fireteam_bonus": t.fireteam_bonus,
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
    t = _rules.type_for(expedition.kind)
    returned = back <= now
    return {
        "id": expedition.id,
        "content_id": expedition.content_id,
        "activity": _activity_name(db, expedition),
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
        "raid": expedition.raid if returned else None,
    }


def _activity_name(db: Session, expedition: Expedition) -> str:
    # Raids aren't catalog content - their name is in the YAML
    if _rules.raid and expedition.kind == _rules.raid.type.kind:
        raid = _rules.raid_by_id(expedition.content_id)
        return raid.name if raid else expedition.content_id
    content = db.get(Content, expedition.content_id)
    return content.name if content else expedition.content_id


def best_chance(db: Session, offer: Offer, now: datetime) -> float | None:
    # The best odds anyone on the bench could get, for the raid strip. A bench is at
    # most a handful of companions, so every team is tried.
    level, all_bonds, active = current_state(db)
    away = away_until(db, now)
    bench = [
        c for c in get_companions()
        if level >= c.unlock_level and c.id not in away
        and not (active and active["companion_id"] == c.id)
    ]
    trips = shared_trips(db, now)
    best = None
    for size in range(1, min(len(bench), offer.type.fireteam) + 1):
        for picked in combinations(bench, size):
            team = list(picked)
            team_bonds = [all_bonds[c.id] for c in team]
            trip = trip_for(db, offer.type, team, team_bonds, now, trips)
            chance = success_chance(offer.type, team, team_bonds, trip.friends, trip.boosts)
            best = chance if best is None else max(best, chance)
    return best


def raid_view(db: Session, now: datetime, run_times: list[datetime]) -> dict | None:
    rules = _rules.raid if _rules else None
    if rules is None or not _rules.raids:
        return None
    week = week_start(now)
    view = {"unlock_level": rules.unlock_level, "week_start": week,
            "week_end": week + timedelta(weeks=1)}
    if current_level(db).level < rules.unlock_level:
        return {**view, "status": "locked", "offer": None, "expedition_id": None,
                "result": None, "cleared": None}
    offer = raid_offer(week)
    sent = db.query(Expedition).filter_by(day_start=week, slot=RAID_SLOT).first()
    result = cleared = None
    if sent and returns_at(sent, run_times)[0] <= now:
        result = "cleared" if sent.success else "wiped"
        cleared = sent.raid["cleared"]

    # Earlier tries at this raid (other weeks): the boss's name is a secret until a
    # fireteam has reached it
    history = [
        e.raid for e in db.query(Expedition)
        .filter(Expedition.content_id == offer.content_id, Expedition.raid.isnot(None),
                Expedition.collected_at.isnot(None), Expedition.id != (sent.id if sent else -1))
        .order_by(Expedition.sent_at)
    ]
    reached = {e["name"] for h in history for e in h["encounters"]}
    last = history[-1] if history else None
    return {
        **view,
        "status": "sent" if sent else "open",
        "expedition_id": sent.id if sent else None,
        "result": result,
        "cleared": cleared,
        "offer": {
            **_offer_view(offer, sent is not None),
            "encounters": [
                {"name": e.name if not e.boss or e.name in reached else None, "boss": e.boss}
                for e in offer.raid.encounters
            ],
            "last_time": None if last is None else {
                "cleared": last["cleared"],
                "total": last["total"],
                "wiped_at": next((e["name"] for e in last["encounters"]
                                  if e["result"] == "wiped"), None),
                "wiped_attempts": next((e["attempts"] for e in last["encounters"]
                                        if e["result"] == "wiped"), None),
            },
            "best_chance": None if sent else best_chance(db, offer, now),
        },
    }


def expeditions_view(db: Session, now: datetime | None = None) -> dict:
    now = now or utcnow()
    start = day_start(now)
    if _rules is None:
        return {"day_start": start, "day_end": start + timedelta(days=1), "offers": [],
                "expeditions": [], "friendships": [], "raid": None}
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
        "raid": raid_view(db, now, run_times),
    }
