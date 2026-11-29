from __future__ import annotations

import logging
import re
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from .bond import bonds, max_bond_level
from .catalog import get_content_dir
from .companions import get_companions
from .db import (
    BountyClaim,
    CompanionPrestige,
    Completion,
    Content,
    Expedition,
    Goal,
    WishClaim,
)
from .db.preferences import get_preference, set_preference
from .expeditions import FriendTierDef, get_expedition_rules, shared_trips
from .habitats import get_habitats
from .progress import current_level
from .trinkets import found_trinkets, get_trinkets, trinket_by_id
from .wishes import GIFT_WISH_ID, get_wish_pool

logger = logging.getLogger(__name__)

# Triumphs: seals made of objectives. Complete every objective in a seal and you can
# wear its title. Seals live in content/triumphs/seals.yaml (its header lists the
# objective types).
#
# Progress is never stored - it's counted from your history each time, including
# history from before tracking. Only the title you're wearing is saved.


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

# The art inside a seal's crest: 15x15 rows of "." (empty), "x" (dim) and "X" (full),
# from content/triumphs/icons.yaml. The app draws whatever rows it's sent.
ART_SIZE = 15
_ART = re.compile(rf"^[.xX]{{{ART_SIZE}}}$")

ObjectiveType = Literal[
    "goals", "bond", "companions", "friendship", "prestige", "wishes", "wish_days",
    "bounties", "expeditions", "trinkets", "seals", "companions_unlocked", "habitats", "skins",
    "traits", "companions_prestiged",
]

# What options each objective type takes: (allowed, required)
OPTIONS: dict[str, tuple[set[str], set[str]]] = {
    "goals": ({"kind", "variant"}, {"kind", "variant"}),
    "bond": ({"level"}, {"level"}),
    "companions": ({"level"}, {"level"}),
    "friendship": ({"tier"}, {"tier"}),
    "prestige": (set(), set()),
    "wishes": (set(), set()),
    "wish_days": ({"per_day", "in_a_row"}, {"per_day"}),
    "bounties": (set(), set()),
    "expeditions": ({"kind", "success"}, set()),
    "trinkets": ({"rarity"}, set()),
    "seals": ({"seals"}, set()),
    "companions_unlocked": (set(), set()),
    "habitats": (set(), set()),
    "skins": (set(), set()),
    "traits": (set(), set()),
    "companions_prestiged": ({"times"}, {"times"}),
}
# Types whose count can be `all`: the target follows the content, so a new dungeon,
# trinket or companion reopens the objective
ALL_TYPES = {"goals", "trinkets", "companions", "companions_unlocked", "habitats", "skins",
             "traits", "companions_prestiged"}
OPTION_FIELDS = ("kind", "variant", "level", "success", "rarity", "tier", "per_day", "in_a_row",
                 "seals", "times")


class ObjectiveDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    type: ObjectiveType
    # How many it takes (for bond, `level` is the target instead). `all` = every one there
    # is, for ALL_TYPES (activity goals: every one still playable).
    count: int | Literal["all"] = 1
    kind: str | None = None
    variant: str | None = None
    level: int | None = None
    success: bool | None = None
    rarity: str | None = None
    # A friendship tier's name, from expeditions.yaml
    tier: str | None = None
    # Wishes granted in one day, and whether the days must run back to back
    per_day: int | None = None
    in_a_row: bool | None = None
    # Seal ids; without them, any other seal counts
    seals: list[str] | None = None
    # Prestiges each companion needs, for companions_prestiged
    times: int | None = None

    @model_validator(mode="after")
    def _options_fit_the_type(self) -> ObjectiveDef:
        allowed, required = OPTIONS[self.type]
        given = {o for o in OPTION_FIELDS if getattr(self, o) is not None}
        if given - allowed:
            hint = ", ".join(sorted(allowed)) or "none"
            raise ValueError(
                f"'{self.name}': {self.type} objectives don't take {sorted(given - allowed)} "
                f"(options: {hint})"
            )
        if required - given:
            missing = sorted(required - given)
            raise ValueError(f"'{self.name}': {self.type} objectives need {missing}")
        if self.count == "all" and self.type not in ALL_TYPES:
            raise ValueError(f"'{self.name}': {self.type} objectives can't count 'all' "
                             f"(only {', '.join(sorted(ALL_TYPES))})")
        if self.count != "all" and self.count < 1:
            raise ValueError(f"'{self.name}': count must be at least 1")
        if self.per_day is not None and self.per_day < 1:
            raise ValueError(f"'{self.name}': per_day must be at least 1")
        if self.times is not None and self.times < 1:
            raise ValueError(f"'{self.name}': times must be at least 1")
        if self.seals is not None:
            if not self.seals:
                raise ValueError(f"'{self.name}': list at least one seal, or leave seals out")
            if "count" in self.model_fields_set and self.count > len(self.seals):
                raise ValueError(f"'{self.name}': count is more than the seals listed")
        return self


class SealDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    title: str
    color: str
    icon: str
    objectives: list[ObjectiveDef]
    # Reserved for harder seals' rewards (trinkets, skins, habitats) - not used yet
    reward: dict | None = None

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        if not _HEX.match(value):
            raise ValueError(f"'{value}' isn't a #RRGGBB color")
        return value.upper()

    @field_validator("objectives")
    @classmethod
    def _has_objectives(cls, objectives: list[ObjectiveDef]) -> list[ObjectiveDef]:
        if not objectives:
            raise ValueError("a seal needs at least one objective")
        return objectives


_seals: list[SealDef] = []
_icons: dict[str, list[str]] = {}


def get_seals_path() -> Path:
    return get_content_dir() / "triumphs" / "seals.yaml"


def get_icons_path() -> Path:
    return get_content_dir() / "triumphs" / "icons.yaml"


def load_icons(path: Path | None = None) -> dict[str, list[str]]:
    global _icons
    path = path or get_icons_path()
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else None
    icons: dict[str, list[str]] = {}
    for name, rows in ((raw or {}).get("icons") or {}).items():
        if not (isinstance(rows, list) and len(rows) == ART_SIZE
                and all(isinstance(r, str) and _ART.match(r) for r in rows)):
            logger.error("Skipping seal icon '%s': it needs %d rows of %d '.', 'x' or 'X'",
                         name, ART_SIZE, ART_SIZE)
            continue
        icons[str(name)] = rows
    _icons = icons
    return _icons


def get_icons() -> dict[str, list[str]]:
    return _icons


def icon_art(name: str) -> list[str]:
    return _icons.get(name) or ["." * ART_SIZE] * ART_SIZE


def load_seals(path: Path | None = None) -> list[SealDef]:
    # One broken seal is logged and skipped, so a typo in a new seal never takes the
    # others down
    global _seals
    path = path or get_seals_path()
    load_icons()
    if not path.exists():
        logger.warning("No seals at %s - the Triumphs tab will be empty", path)
        _seals = []
        return _seals
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    loaded: list[SealDef] = []
    for entry in raw.get("seals") or []:
        try:
            seal = SealDef.model_validate(entry)
        except Exception as exc:
            label = entry.get("id", "?") if isinstance(entry, dict) else "?"
            logger.error("Skipping seal '%s': %s", label, exc)
            continue
        if seal.icon not in _icons:
            logger.error("Skipping seal '%s': unknown icon '%s' (icons.yaml has: %s)",
                         seal.id, seal.icon, ", ".join(sorted(_icons)))
            continue
        if any(s.id == seal.id for s in loaded):
            logger.error("Skipping seal '%s': another seal already has that id", seal.id)
            continue
        loaded.append(seal)
    _seals = _check_seal_references(loaded)
    logger.info("Seals loaded: %s", ", ".join(s.id for s in _seals) or "none")
    return _seals


def builds_on_seals(seal: SealDef) -> bool:
    return any(o.type == "seals" for o in seal.objectives)


def _check_seal_references(seals: list[SealDef]) -> list[SealDef]:
    # A seals objective may only count ordinary seals (ones with no seals objective of
    # their own), which rules out loops and keeps the counting to two passes
    ordinary = {s.id for s in seals if not builds_on_seals(s)}
    kept = []
    for seal in seals:
        bad = [i for o in seal.objectives if o.type == "seals" for i in (o.seals or [])
               if i not in ordinary]
        if bad:
            logger.error("Skipping seal '%s': it counts %s, which aren't seals without seal "
                         "objectives of their own", seal.id, bad)
            continue
        kept.append(seal)
    return kept


def friend_tier_named(name: str) -> FriendTierDef | None:
    rules = get_expedition_rules()
    tiers = rules.friendship.tiers if rules else []
    return next((t for t in tiers if t.name.casefold() == name.casefold()), None)


def check_objectives(db: Session) -> None:
    # Objectives name things that load separately (catalog goals, friendship tiers, the
    # daily wish limit, the companion roster), so check them once everything is in. Just
    # warnings - the objective can't be completed until it's fixed.
    pairs = {
        (kind, variant)
        for kind, variant in db.query(Content.kind, Goal.variant).join(
            Goal, Goal.content_id == Content.id
        )
    }
    pool = get_wish_pool()
    companions = len(get_companions())
    ordinary = sum(1 for s in _seals if not builds_on_seals(s))
    totals = {"companions": companions, "companions_unlocked": companions,
              "companions_prestiged": companions,
              "habitats": len(get_habitats()),
              "skins": sum(1 for c in get_companions() for v in c.variants if v.seal is None),
              "traits": sum(len(c.traits) for c in get_companions())}
    for seal in _seals:
        for o in seal.objectives:
            total = totals.get(o.type)
            match o.type:
                case "goals" if (o.kind, o.variant) not in pairs:
                    why = f"no catalog {o.kind} has a '{o.variant}' goal"
                case "bond" | "companions" if o.level > max_bond_level():
                    why = f"Bond only goes up to {max_bond_level()}"
                case "friendship" if friend_tier_named(o.tier) is None:
                    why = f"no friendship tier is called '{o.tier}'"
                case "wish_days" if pool and o.per_day > pool.daily_limit:
                    why = f"only {pool.daily_limit} wishes can be granted a day"
                case "seals" if o.seals is None and o.count > ordinary:
                    why = f"there are only {ordinary} seals it can count"
                case _ if total is not None and o.count != "all" and o.count > total:
                    noun = "companions" if o.type.startswith("companions") else o.type
                    why = f"there are only {total} {noun}"
                case _:
                    continue
            logger.warning("Seal '%s' objective '%s': %s - it can't be completed",
                           seal.id, o.name, why)


def get_seals() -> list[SealDef]:
    return _seals


class _Facts:
    # Counts that objectives ask for, each worked out once per request
    def __init__(self, db: Session) -> None:
        self.db = db
        self._cache: dict[object, object] = {}
        # Ordinary seals found complete so far; seal_views fills it before it gets to the
        # seals that count them
        self.completed_seals: set[str] = set()

    def _once(self, key: object, compute: Callable[[], object]):
        if key not in self._cache:
            self._cache[key] = compute()
        return self._cache[key]

    def goals(self, kind: str, variant: str, playable: bool = False) -> int:
        # Different content with that goal complete. Implied completions are rows too, so a
        # solo flawless counts as a solo. `playable` leaves out vaulted content, for `all`.
        def count() -> int:
            q = (self.db.query(func.count(func.distinct(Goal.content_id)))
                 .join(Completion, Completion.goal_id == Goal.id)
                 .join(Content, Content.id == Goal.content_id)
                 .filter(Content.kind == kind, Goal.variant == variant))
            if playable:
                q = q.filter(Content.available.is_(True))
            return q.scalar() or 0
        return self._once(("goals", kind, variant, playable), count)

    def playable_goals(self, kind: str, variant: str) -> int:
        # How many there are to do, for `count: all`
        return self._once(("playable", kind, variant), lambda: (
            self.db.query(func.count(Goal.id))
            .join(Content, Content.id == Goal.content_id)
            .filter(Content.kind == kind, Goal.variant == variant,
                    Content.available.is_(True))
            .scalar() or 0
        ))

    def _bonds(self) -> dict:
        return self._once("bonds", lambda: bonds(self.db))

    def best_bond(self) -> int:
        return max((b.best_level for b in self._bonds().values()), default=1)

    def companions_at(self, level: int) -> int:
        # Highest level ever, so prestiging never takes one away
        return sum(1 for b in self._bonds().values() if b.best_level >= level)

    def _unlocked_companions(self) -> list:
        # Unlocked by player level; a locked companion's Bond 1 starter trait doesn't count
        level = self._once("level", lambda: current_level(self.db).level)
        return [c for c in get_companions() if c.unlock_level <= level]

    def companions_unlocked(self) -> int:
        return len(self._unlocked_companions())

    def habitats(self) -> int:
        level = self._once("level", lambda: current_level(self.db).level)
        return sum(1 for h in get_habitats() if level >= h.unlock_level)

    def skins(self) -> int:
        # Colors unlock by the companion's own Bond (highest ever, so prestige keeps them)
        # and prestiges. Skins that need a seal don't count, so seals never wait on seals.
        bond = self._bonds()
        return sum(
            1 for c in self._unlocked_companions() for v in c.variants
            if v.seal is None and v.met(bond[c.id].best_level, bond[c.id].prestige, ())
        )

    def traits(self) -> int:
        bond = self._bonds()
        return sum(
            1 for c in self._unlocked_companions() for t in c.traits
            if t.unlocked(bond[c.id].best_level, bond[c.id].prestige)
        )

    def prestiges_by_companion(self) -> list[int]:
        return [b.prestige for b in self._bonds().values()]

    def pair_trips(self) -> list[int]:
        # Every pair's shared expeditions, most first
        return self._once("trips", lambda: sorted(shared_trips(self.db).values(), reverse=True))

    def prestiges(self) -> int:
        return self._once("prestige", lambda: self.db.query(CompanionPrestige).count())

    def wishes(self) -> int:
        return self._once("wishes", lambda: (
            self.db.query(WishClaim).filter(WishClaim.wish_id != GIFT_WISH_ID).count()
        ))

    def wishes_by_day(self) -> dict[datetime, int]:
        return self._once("wish_days", lambda: dict(
            self.db.query(WishClaim.day_start, func.count())
            .filter(WishClaim.wish_id != GIFT_WISH_ID)
            .group_by(WishClaim.day_start)
        ))

    def bounties(self) -> int:
        return self._once("bounties", lambda: self.db.query(BountyClaim).count())

    def expeditions(self, kind: str | None, success: bool | None) -> int:
        def count() -> int:
            q = self.db.query(Expedition).filter(Expedition.collected_at.is_not(None))
            if kind is not None:
                q = q.filter(Expedition.kind == kind)
            if success is not None:
                q = q.filter(Expedition.success.is_(success))
            return q.count()
        return self._once(("expeditions", kind, success), count)

    def trinkets(self, rarity: str | None, defined_only: bool = False) -> int:
        # `defined_only` (for `all`) skips found trinkets that have since left the game
        def count() -> int:
            found = found_trinkets(self.db)
            if rarity is None and not defined_only:
                return len(found)
            return sum(
                1 for tid in found if (t := trinket_by_id(tid)) is not None
                and rarity in (None, t.rarity)
            )
        return self._once(("trinkets", rarity, defined_only), count)


def _target(o: ObjectiveDef, facts: _Facts) -> int:
    # At least 1 for `all`, so a type with nothing in it yet isn't done for free
    match o.type:
        case "bond":
            return o.level
        case "companions_prestiged" if o.count == 1:
            # One companion: show the best one's prestiges ("2/3")
            return o.times
        case "companions" | "companions_unlocked" | "companions_prestiged" if o.count == "all":
            return max(1, len(get_companions()))
        case "goals" if o.count == "all":
            return max(1, facts.playable_goals(o.kind, o.variant))
        case "trinkets" if o.count == "all":
            return max(1, sum(1 for t in get_trinkets() if o.rarity in (None, t.rarity)))
        case "habitats" if o.count == "all":
            return max(1, len(get_habitats()))
        case "skins" if o.count == "all":
            return max(1, sum(len(c.variants) for c in get_companions()))
        case "traits" if o.count == "all":
            return max(1, sum(len(c.traits) for c in get_companions()))
        case "friendship" if o.count == 1:
            # One pair: show its trips toward the tier ("9/15")
            tier = friend_tier_named(o.tier)
            return tier.at if tier else 1
        case "wish_days" if o.count == 1:
            # One day: show the best day's wishes ("5/7")
            return o.per_day
        case "seals" if o.seals and "count" not in o.model_fields_set:
            return len(o.seals)
    return o.count


def _wish_days(days: dict[datetime, int], o: ObjectiveDef) -> int:
    if o.count == 1:
        return max(days.values(), default=0)
    full = sorted(day for day, wishes in days.items() if wishes >= o.per_day)
    if not o.in_a_row:
        return len(full)
    best = run = 0
    for i, day in enumerate(full):
        run = run + 1 if i and day - full[i - 1] == timedelta(days=1) else 1
        best = max(best, run)
    return best


def _progress(o: ObjectiveDef, facts: _Facts) -> int:
    match o.type:
        case "goals":
            return facts.goals(o.kind, o.variant, playable=o.count == "all")
        case "bond":
            return facts.best_bond()
        case "companions":
            return facts.companions_at(o.level)
        case "companions_prestiged":
            prestiges = facts.prestiges_by_companion()
            if o.count == 1:
                return max(prestiges, default=0)
            return sum(1 for n in prestiges if n >= o.times)
        case "friendship":
            tier = friend_tier_named(o.tier)
            trips = facts.pair_trips()
            if tier is None:
                return 0
            if o.count == 1:
                return trips[0] if trips else 0
            return sum(1 for t in trips if t >= tier.at)
        case "prestige":
            return facts.prestiges()
        case "wishes":
            return facts.wishes()
        case "wish_days":
            return _wish_days(facts.wishes_by_day(), o)
        case "bounties":
            return facts.bounties()
        case "expeditions":
            return facts.expeditions(o.kind, o.success)
        case "trinkets":
            return facts.trinkets(o.rarity, defined_only=o.count == "all")
        case "companions_unlocked":
            return facts.companions_unlocked()
        case "habitats":
            return facts.habitats()
        case "skins":
            return facts.skins()
        case "traits":
            return facts.traits()
        case "seals":
            done = facts.completed_seals
            return len(done & set(o.seals)) if o.seals else len(done)
    return 0


def _seal_view(seal: SealDef, facts: _Facts) -> dict:
    objectives = []
    for o in seal.objectives:
        target = _target(o, facts)
        # Capped at the target, so "31/25 wishes" reads "25/25"
        progress = min(_progress(o, facts), target)
        objectives.append({
            "name": o.name,
            "description": o.description,
            "progress": progress,
            "target": target,
            "complete": progress >= target,
        })
    done = sum(1 for o in objectives if o["complete"])
    return {
        "id": seal.id,
        "name": seal.name,
        "title": seal.title,
        "color": seal.color,
        "icon": seal.icon,
        "art": icon_art(seal.icon),
        "objectives": objectives,
        "completed": done,
        "total": len(objectives),
        "complete": done == len(objectives),
    }


def seal_views(db: Session) -> list[dict]:
    facts = _Facts(db)
    views = {}
    # Ordinary seals first, so the seals that count them know which are complete
    for seal in sorted(_seals, key=builds_on_seals):
        views[seal.id] = _seal_view(seal, facts)
        if views[seal.id]["complete"] and not builds_on_seals(seal):
            facts.completed_seals.add(seal.id)
    return [views[s.id] for s in _seals]


# The seal whose title you're wearing: {"seal_id": ...}
TITLE_KEY = "title"


def title_view(seal: dict) -> dict:
    return {"seal_id": seal["id"], "title": seal["title"], "color": seal["color"],
            "icon": seal["icon"], "art": seal["art"]}


def current_title(db: Session, views: list[dict] | None = None) -> dict | None:
    # The title you're wearing, as long as its seal still exists and is still complete
    # (a seal edited to add an objective takes the title off until you finish it)
    seal_id = (get_preference(TITLE_KEY) or {}).get("seal_id")
    if not seal_id:
        return None
    views = views if views is not None else seal_views(db)
    seal = next((s for s in views if s["id"] == seal_id), None)
    return title_view(seal) if seal and seal["complete"] else None


class TitleError(Exception):
    pass


def set_title(db: Session, seal_id: str | None) -> dict | None:
    if seal_id is None:
        set_preference(TITLE_KEY, {"seal_id": None})
        return None
    seal = next((s for s in seal_views(db) if s["id"] == seal_id), None)
    if seal is None:
        raise TitleError(f"Unknown seal '{seal_id}'")
    if not seal["complete"]:
        raise TitleError(f"Complete {seal['name']} to earn its title")
    set_preference(TITLE_KEY, {"seal_id": seal_id})
    return title_view(seal)
