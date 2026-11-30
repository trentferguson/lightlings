from __future__ import annotations

import logging
import random
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import yaml
from PIL import Image
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy.orm import Session

from .bond import BondInfo
from .catalog import get_content_dir
from .companions import display_names, encode_frames
from .db import Content, Expedition
from .db.preferences import get_preference, set_preference
from .traits import WEEKDAYS, _bool, _count, _hours, _in_hours, _weekdays

logger = logging.getLogger(__name__)

# Trinkets: collectibles companions bring home from expeditions. Definitions and
# sprites are in content/trinkets/ (see its README). What you own is never stored -
# it's the loot on your collected expeditions.


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

ANY = "any"


class RarityDef(BaseModel):
    name: str
    color: str
    # How often a drop is this rarity, relative to the others
    weight: float

    @field_validator("color")
    @classmethod
    def _color(cls, value: str) -> str:
        if not _HEX.match(value):
            raise ValueError(f"'{value}' isn't a #RRGGBB color")
        return value.upper()

    @field_validator("weight")
    @classmethod
    def _weight(cls, value: float) -> float:
        if value <= 0:
            raise ValueError("weight must be above 0")
        return value


# Rarer trinkets have an ability: a small expedition bonus that works while a
# companion on the fireteam has the trinket on display. It acts at send, when the
# odds, loot and trip length are rolled and stored, so swapping trinkets later never
# rewrites an expedition. Abilities never touch Bond, which is derived from history.

# Numeric effects: effect -> rarity -> allowed range. The loader only checks that the
# effect exists; tests/test_pricing.py holds shipped trinkets to the ranges
# (ability_range, which also allows conditional abilities more).
ABILITY_EFFECTS: dict[str, dict[str, tuple[float, float]]] = {
    # Added to the success chance (the overall cap still applies)
    "success": {"rare": (0.02, 0.03), "legendary": (0.04, 0.05), "exotic": (0.06, 0.08)},
    "loot_chance": {"rare": (1.1, 1.15), "legendary": (1.15, 1.25), "exotic": (1.25, 1.35)},
    # Raises the expedition's rarity_boost by this share, like a specialist does
    "rarity_boost": {"rare": (0.1, 0.15), "legendary": (0.15, 0.25), "exotic": (0.25, 0.35)},
    # Shortens the trip by this share
    "faster": {"rare": (0.1, 0.1), "legendary": (0.15, 0.15), "exotic": (0.2, 0.25)},
    # A wipe's drop chance is multiplied by this instead of loot.failure_chance. Raid
    # wipes never drop, so it does nothing there.
    "salvage": {"rare": (0.5, 0.5), "legendary": (0.65, 0.65), "exotic": (1.0, 1.0)},
    # Each run played while they're out cuts this many times run_speedup_minutes
    "comms_relay": {"rare": (1.5, 1.5), "legendary": (2.0, 2.0), "exotic": (2.5, 3.0)},
    # Rewind: a failed roll gets a second try at this share of the odds. Worth
    # (1 - p) x p x value, so at 0.4 it peaks at +10% for a 50/50 trip.
    "second_chance": {"exotic": (0.3, 0.4)},
}

# On/off effects (`effect: { new_stock: true }`) -> the rarities allowed them
FLAG_EFFECTS: dict[str, tuple[str, ...]] = {
    # A duplicate find becomes an unfound trinket of the same rarity, if one can drop there
    "new_stock": ("rare", "legendary", "exotic"),
    # The carrier counts as a specialist (odds, rarity, finder, report line)
    "honorary_specialist": ("exotic",),
    # Pairs that include the carrier count one friendship tier higher, for the odds
    "friendship_bracelet": ("legendary", "exotic"),
    # The strongest other trinket on the fireteam counts twice (ECHOABLE effects only)
    "echo": ("exotic",),
}

# rarity_floor's value is a rarity: anything found is at least that. Stops at uncommon,
# since a rare floor would make most drops rare (use rarity_boost for that).
RARITY_FLOOR: dict[str, tuple[str, ...]] = {"rare": ("uncommon",), "legendary": ("uncommon",)}

# An ability with `when:` only works some of the time, so it may reach the next rarity's
# ceiling (the traits' OCCASIONAL_BOND rule)
CONDITIONAL_CEILING: dict[str, dict[str, float]] = {
    "success": {"rare": 0.05, "legendary": 0.08, "exotic": 0.10},
    "loot_chance": {"rare": 1.25, "legendary": 1.35, "exotic": 1.45},
    "rarity_boost": {"rare": 0.25, "legendary": 0.35, "exotic": 0.45},
    "faster": {"rare": 0.15, "legendary": 0.25, "exotic": 0.30},
}

STACKABLE = ("success", "loot_chance", "rarity_boost", "faster")
# What an echo can repeat: the bonuses that add up or multiply. The best-one-counts
# effects (salvage, comms relay, the on/off ones) would gain nothing from a second copy.
ECHOABLE = STACKABLE
EFFECT_KINDS = (*ABILITY_EFFECTS, *FLAG_EFFECTS, "rarity_floor")

WEEKEND = ("fri", "sat", "sun", "mon")


@dataclass(frozen=True)
class TripContext:
    # What an ability's `when` and `stacks` can look at: one carrier on one expedition,
    # as of sending. Everything here is known then, so the outcome can be stored.
    team_size: int
    # By its own specialty (an honorary specialist doesn't count)
    specialist: bool
    # Has a friendship tier with someone else on the fireteam
    with_friend: bool
    # Best Bond level ever, so prestiging never weakens a trinket
    carrier_bond: int
    # The last report you collected was a wipe. Only collected ones: an expedition still
    # out has a secret outcome, and the send screen's odds would give it away.
    after_wipe: bool
    # Send time in the player's time zone (LL_TIMEZONE)
    local_time: datetime


@dataclass(frozen=True)
class TripCondition:
    parse: Callable[[Any], Any]
    check: Callable[[TripContext, Any], bool]
    label: Callable[[Any], str]


def _hour_label(hour: int) -> str:
    hour %= 24
    return f"{hour % 12 or 12}{'am' if hour < 12 else 'pm'}"


TRIP_CONDITIONS: dict[str, TripCondition] = {
    "alone": TripCondition(_bool, lambda ctx, v: (ctx.team_size == 1) == v,
                           lambda v: "Alone" if v else "With company"),
    "fireteam_size": TripCondition(_count, lambda ctx, v: ctx.team_size >= v,
                                   lambda v: f"Teams of {v}+"),
    "specialist": TripCondition(_bool, lambda ctx, v: ctx.specialist == v,
                                lambda v: "As a specialist" if v else "Off-specialty"),
    "with_friend": TripCondition(_bool, lambda ctx, v: ctx.with_friend == v,
                                 lambda v: "With a friend" if v else "Without friends"),
    "after_wipe": TripCondition(_bool, lambda ctx, v: ctx.after_wipe == v,
                                lambda v: "After a wipe" if v else "After a clear"),
    "weekend": TripCondition(
        _bool, lambda ctx, v: (WEEKDAYS[ctx.local_time.weekday()] in WEEKEND) == v,
        lambda v: "Fri–Mon" if v else "Tue–Thu",
    ),
    "weekday": TripCondition(
        _weekdays, lambda ctx, v: WEEKDAYS[ctx.local_time.weekday()] in v,
        lambda v: ", ".join(d.title() for d in v),
    ),
    "hour": TripCondition(_hours, lambda ctx, v: _in_hours(ctx.local_time.hour, v),
                          lambda v: f"{_hour_label(v[0])}–{_hour_label(v[1])}"),
}

# What a growing ability counts (stacks.per), and how the app says it
TRIP_COUNTS: dict[str, tuple[Callable[[TripContext], int], str]] = {
    "teammates": (lambda ctx: ctx.team_size - 1, "teammate"),
    "carrier_bond": (lambda ctx: ctx.carrier_bond, "Bond level"),
}


class AbilityStacksDef(BaseModel):
    # The value applies once per count, up to `max` in total
    per: str
    max: float

    @field_validator("per")
    @classmethod
    def _known_count(cls, per: str) -> str:
        if per not in TRIP_COUNTS:
            raise ValueError(f"stacks.per '{per}' isn't a count (use: {', '.join(TRIP_COUNTS)})")
        return per


class AbilityDef(BaseModel):
    name: str
    description: str
    # Only on these expedition kinds (expeditions.yaml types); empty = every one
    kinds: list[str] = []
    # A number for most effects, true for the on/off ones, a rarity for rarity_floor
    effect: dict[str, Any]
    # Every condition must hold when the team is sent (TRIP_CONDITIONS)
    when: dict[str, Any] = {}
    stacks: AbilityStacksDef | None = None

    @model_validator(mode="after")
    def _one_known_effect(self) -> AbilityDef:
        if len(self.effect) != 1:
            raise ValueError(f"give exactly one effect (one of: {', '.join(EFFECT_KINDS)})")
        kind, value = next(iter(self.effect.items()))
        if kind not in EFFECT_KINDS:
            raise ValueError(
                f"unknown effect '{kind}' (expected one of: {', '.join(EFFECT_KINDS)})"
            )
        if kind in FLAG_EFFECTS:
            if value is not True:
                raise ValueError(f"{kind} is on or off - write `{kind}: true`")
        elif kind == "rarity_floor":
            if not isinstance(value, str):
                raise ValueError("rarity_floor names a rarity, e.g. uncommon")
        else:
            if not isinstance(value, int | float) or isinstance(value, bool):
                raise ValueError(f"{kind} needs a number")
            if kind == "loot_chance" and value <= 1:
                raise ValueError("loot_chance multiplies the drop chance, so it must be above 1")
            if kind == "faster" and not 0 < value < 1:
                raise ValueError("faster is a share of the trip, between 0 and 1")
            if kind == "salvage" and not 0 < value <= 1:
                raise ValueError("salvage multiplies a wipe's drop chance, between 0 and 1")
            if kind == "comms_relay" and value <= 1:
                raise ValueError("comms_relay multiplies the speed-up per run - above 1")
            if kind == "second_chance" and not 0 < value <= 1:
                raise ValueError("second_chance is a share of the odds, between 0 and 1")
            if value <= 0:
                raise ValueError(f"{kind} must be above 0 - an ability is a bonus")
        parsed = {}
        for name, raw in self.when.items():
            condition = TRIP_CONDITIONS.get(name)
            if condition is None:
                raise ValueError(
                    f"unknown condition '{name}' (use: {', '.join(TRIP_CONDITIONS)})"
                )
            try:
                parsed[name] = condition.parse(raw)
            except ValueError as exc:
                raise ValueError(f"when.{name} {exc}") from exc
        self.when = parsed
        if self.stacks:
            if self.when:
                raise ValueError("use `when` or `stacks`, not both - one keeps the card readable")
            if kind not in STACKABLE:
                raise ValueError(f"only {', '.join(STACKABLE)} can stack")
            if self.stacks.max <= (1 if kind == "loot_chance" else 0):
                raise ValueError("stacks.max is the total, so it must be a bonus")
        return self

    @property
    def effect_kind(self) -> str:
        return next(iter(self.effect))

    @property
    def value(self) -> Any:
        return next(iter(self.effect.values()))

    def applies(self, expedition_kind: str, ctx: TripContext | None = None) -> bool:
        if self.kinds and expedition_kind not in self.kinds:
            return False
        if ctx is None:
            return True
        if self.stacks and TRIP_COUNTS[self.stacks.per][0](ctx) <= 0:
            return False
        return all(TRIP_CONDITIONS[name].check(ctx, v) for name, v in self.when.items())

    def amount(self, ctx: TripContext) -> Any:
        # The value on this trip: grown by its count, if it stacks
        if not self.stacks:
            return self.value
        count = TRIP_COUNTS[self.stacks.per][0](ctx)
        if self.effect_kind == "loot_chance":
            return round(1 + min((self.value - 1) * count, self.stacks.max - 1), 4)
        return round(min(self.value * count, self.stacks.max), 4)

    def label_for(self, value: Any) -> str:
        # How the app shows a value: "+3%", "×1.2", "-25%", "No repeats"
        kind = self.effect_kind
        if kind == "loot_chance":
            return f"×{value:g}"
        if kind == "comms_relay":
            return f"×{value:g} per run"
        if kind == "salvage":
            return f"{round(value * 100):g}% on wipes"
        if kind == "second_chance":
            return f"{round(value * 100):g}% rewind"
        if kind == "echo":
            return "Echo"
        if kind == "new_stock":
            return "No repeats"
        if kind == "honorary_specialist":
            return "Specialist"
        if kind == "friendship_bracelet":
            return "+1 friend tier"
        if kind == "rarity_floor":
            rarity = _rarities.get(value)
            return f"{rarity.name if rarity else str(value).title()}+"
        sign = "-" if kind == "faster" else "+"
        return f"{sign}{round(value * 100, 1):g}%"

    def value_label(self) -> str:
        if self.stacks:
            return f"up to {self.label_for(self.stacks.max)}"
        return self.label_for(self.value)

    def condition_label(self) -> str | None:
        # When it works, for the app: "Fri–Mon", "Alone · After a wipe", "+2% per teammate"
        if self.stacks:
            return f"{self.label_for(self.value)} per {TRIP_COUNTS[self.stacks.per][1]}"
        labels = [TRIP_CONDITIONS[n].label(v) for n, v in self.when.items()]
        if self.effect_kind == "echo":
            # It has nothing to repeat on its own
            labels.append("With another trinket")
        return " · ".join(labels) or None


def ability_range(ability: AbilityDef, rarity: str) -> tuple[float, float] | None:
    # The allowed value for a numeric ability at this rarity; None = not allowed at all.
    # A stacking ability's `max` (its fully grown value) is what's held to it.
    ranges = ABILITY_EFFECTS.get(ability.effect_kind)
    if ranges is None or rarity not in ranges:
        return None
    low, high = ranges[rarity]
    if ability.when and ability.effect_kind in CONDITIONAL_CEILING:
        high = CONDITIONAL_CEILING[ability.effect_kind][rarity]
    return low, high


def ability_allowed(ability: AbilityDef, rarity: str) -> bool:
    # The non-numeric effects' rarity rules (FLAG_EFFECTS, RARITY_FLOOR)
    kind = ability.effect_kind
    if kind in FLAG_EFFECTS:
        return rarity in FLAG_EFFECTS[kind]
    if kind == "rarity_floor":
        return ability.value in RARITY_FLOOR.get(rarity, ())
    return ability_range(ability, rarity) is not None


class TrinketDef(BaseModel):
    id: str
    name: str
    rarity: str
    flavor: str
    # "any", an expedition kind, or a content id
    sources: list[str] = [ANY]
    # Only trinkets of `ability_rarity` and up may have one
    ability: AbilityDef | None = None
    # A level gift: yours on reaching this player level, and never an expedition drop
    gift_level: int | None = None

    @model_validator(mode="after")
    def _gift(self) -> TrinketDef:
        if self.gift_level is None:
            return self
        if self.gift_level < 1:
            raise ValueError("gift_level must be 1 or more")
        if "sources" in self.model_fields_set:
            raise ValueError("a level gift never drops, so it can't have sources")
        self.sources = []
        return self


class TrinketFile(BaseModel):
    # Lowest to highest, in file order
    rarities: dict[str, RarityDef]
    # The lowest rarity that can have an ability; None = no abilities at all
    ability_rarity: str | None = None
    trinkets: list[TrinketDef] = []

    @model_validator(mode="after")
    def _known_rarities(self) -> TrinketFile:
        if not self.rarities:
            raise ValueError("needs at least one rarity")
        if self.ability_rarity is not None and self.ability_rarity not in self.rarities:
            raise ValueError(
                f"ability_rarity '{self.ability_rarity}' isn't a rarity "
                f"(expected one of: {', '.join(self.rarities)})"
            )
        ids = [t.id for t in self.trinkets]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate trinket ids")
        return self


@dataclass
class Trinket:
    id: str
    name: str
    rarity: str
    flavor: str
    sources: list[str]
    width: int
    height: int
    # "#RRGGBBAA" per index, and rows of index characters (same as companions)
    palette: list[str]
    rows: list[str]
    ability: AbilityDef | None = None
    gift_level: int | None = None


_rarities: dict[str, RarityDef] = {}
_trinkets: list[Trinket] = []


def get_trinkets_dir() -> Path:
    return get_content_dir() / "trinkets"


def load_trinkets(folder: Path | None = None) -> list[Trinket]:
    # A broken trinket (missing PNG, unknown rarity) is logged and skipped, like a
    # broken companion
    global _rarities, _trinkets
    folder = folder or get_trinkets_dir()
    path = folder / "trinkets.yaml"
    if not path.exists():
        logger.warning("No trinkets at %s - expeditions won't drop loot", path)
        _rarities, _trinkets = {}, []
        return _trinkets
    config = TrinketFile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    loaded = []
    for definition in config.trinkets:
        try:
            loaded.append(_load_one(folder, definition, config.rarities, config.ability_rarity))
        except Exception as exc:
            logger.error("Skipping trinket '%s': %s", definition.id, exc)
    _rarities, _trinkets = config.rarities, loaded
    logger.info("Trinkets loaded: %s", ", ".join(t.id for t in loaded) or "none")
    return _trinkets


def _load_one(
    folder: Path, definition: TrinketDef, rarities: dict[str, RarityDef],
    ability_rarity: str | None,
) -> Trinket:
    if definition.rarity not in rarities:
        raise ValueError(
            f"unknown rarity '{definition.rarity}' (expected one of: {', '.join(rarities)})"
        )
    if definition.ability:
        tiers = list(rarities)
        if ability_rarity is None:
            raise ValueError("has an ability, but ability_rarity isn't set")
        if tiers.index(definition.rarity) < tiers.index(ability_rarity):
            raise ValueError(
                f"only {ability_rarity} trinkets and up can have an ability "
                f"(this one is {definition.rarity})"
            )
        ability = definition.ability
        if ability.effect_kind == "rarity_floor" and ability.value not in rarities:
            raise ValueError(
                f"rarity_floor '{ability.value}' isn't a rarity "
                f"(expected one of: {', '.join(rarities)})"
            )
    sprite = folder / f"{definition.id}.png"
    if not sprite.exists():
        raise ValueError(f"needs a sprite at {sprite.name}")
    image = Image.open(sprite).convert("RGBA")
    w, h = image.size
    palette, [rows] = encode_frames(image, w, h, 1, definition.id)
    return Trinket(
        id=definition.id,
        name=definition.name,
        rarity=definition.rarity,
        flavor=definition.flavor,
        sources=definition.sources,
        width=w,
        height=h,
        palette=palette,
        rows=rows,
        ability=definition.ability,
        gift_level=definition.gift_level,
    )


def check_sources(db: Session, expedition_kinds: set[str]) -> None:
    # Sources name expedition kinds and catalog content, which load separately, so a
    # typo is only caught once everything's loaded. Just a warning - the trinket won't
    # drop from the misspelled place.
    content_ids = {cid for (cid,) in db.query(Content.id)}
    for trinket in _trinkets:
        unknown = set(trinket.sources) - {ANY} - expedition_kinds - content_ids
        if unknown:
            logger.warning(
                "Trinket '%s' has unknown sources %s - it won't drop there",
                trinket.id, sorted(unknown),
            )
        if trinket.ability and set(trinket.ability.kinds) - expedition_kinds:
            logger.warning(
                "Trinket '%s' ability names unknown expedition kinds %s - it won't work there",
                trinket.id, sorted(set(trinket.ability.kinds) - expedition_kinds),
            )


def get_trinkets() -> list[Trinket]:
    return _trinkets


def get_rarities() -> dict[str, RarityDef]:
    return _rarities


def trinket_by_id(trinket_id: str) -> Trinket | None:
    return next((t for t in _trinkets if t.id == trinket_id), None)


def can_drop(trinket: Trinket, kind: str, content_id: str) -> bool:
    return any(s in (ANY, kind, content_id) for s in trinket.sources)


def roll(
    rng: random.Random, *, kind: str, content_id: str, rarity_boost: float = 1.0,
    top_tier_bonus: float = 1.0, floor: str | None = None, owned: set[str] | None = None,
) -> Trinket | None:
    # Picks which trinket a drop is (whether there is one is the caller's roll): a
    # rarity by weight, then a trinket of that rarity this destination can drop.
    # rarity_boost lifts each tier above the lowest by that factor per step, so dungeons
    # lean rarer than lost sectors. top_tier_bonus multiplies the top tier only
    # (bad-luck protection). `floor` bumps a lower roll up to that rarity; `owned`
    # (new_stock) swaps a duplicate for an unfound trinket of the same rarity.
    tiers = list(_rarities)
    eligible = [t for t in _trinkets if can_drop(t, kind, content_id)]
    if not tiers or not eligible:
        return None
    weights = [_rarities[r].weight * rarity_boost**i for i, r in enumerate(tiers)]
    weights[-1] *= top_tier_bonus
    tier = rng.choices(range(len(tiers)), weights=weights)[0]
    lowest = tiers.index(floor) if floor in tiers else 0
    tier = max(tier, lowest)

    by_tier = {r: [t for t in eligible if t.rarity == r] for r in tiers}
    # Nothing at that rarity here: step down to the nearest tier that has something
    # (not below the floor), else up, else below the floor after all
    order = (list(range(tier, lowest - 1, -1)) + list(range(tier + 1, len(tiers)))
             + list(range(lowest - 1, -1, -1)))
    for i in order:
        pool = by_tier[tiers[i]]
        if pool:
            pick = rng.choice(pool)
            if owned is not None and pick.id in owned:
                fresh = [t for t in pool if t.id not in owned]
                if fresh:
                    pick = rng.choice(fresh)
            return pick
    return None


def top_rarity() -> str | None:
    return next(reversed(_rarities), None) if _rarities else None


@dataclass
class Found:
    count: int
    first_at: datetime
    # Companion id
    first_finder: str
    first_content_id: str


def found_trinkets(db: Session) -> dict[str, Found]:
    found: dict[str, Found] = {}
    collected = (
        db.query(Expedition)
        .filter(Expedition.collected_at.is_not(None), Expedition.loot.is_not(None))
        .order_by(Expedition.collected_at)
    )
    for expedition in collected:
        if not expedition.loot:
            continue
        trinket_id = expedition.loot["trinket_id"]
        if trinket_id in found:
            found[trinket_id].count += 1
        else:
            found[trinket_id] = Found(
                count=1,
                first_at=expedition.collected_at,
                first_finder=expedition.loot["finder"],
                first_content_id=expedition.content_id,
            )
    return found


def gifts_between(after: int, up_to: int) -> list[Trinket]:
    # Level gifts for levels in (after, up_to]
    return [t for t in _trinkets if t.gift_level is not None and after < t.gift_level <= up_to]


def owned_trinkets(db: Session, level: int | None = None) -> set[str]:
    # Found on collected expeditions, plus the level gifts you've reached. Pass `level`
    # when the caller already has it.
    if level is None:
        from .progress import current_level

        level = current_level(db).level
    return set(found_trinkets(db)) | {t.id for t in gifts_between(0, level)}


def rarity_view(rarity_id: str) -> dict:
    rarity = _rarities.get(rarity_id)
    return {
        "rarity": rarity_id,
        "rarity_name": rarity.name if rarity else rarity_id.title(),
        "color": rarity.color if rarity else "#C9CED8",
    }


def ability_view(ability: AbilityDef) -> dict:
    return {
        "name": ability.name,
        "description": ability.description,
        "effect": ability.effect_kind,
        "value": ability.value,
        "value_label": ability.value_label(),
        "kinds": ability.kinds,
        "condition": ability.condition_label(),
    }


def trinket_view(trinket: Trinket) -> dict:
    return {
        "id": trinket.id,
        "name": trinket.name,
        "flavor": trinket.flavor,
        **rarity_view(trinket.rarity),
        "width": trinket.width,
        "height": trinket.height,
        "palette": trinket.palette,
        "rows": trinket.rows,
        "ability": ability_view(trinket.ability) if trinket.ability else None,
        "gift_level": trinket.gift_level,
    }


def _describe_source(
    db: Session, source: str, type_names: dict[str, str], raid_names: dict[str, str]
) -> str:
    if source == ANY:
        return "Any expedition"
    if source in type_names:
        return f"{type_names[source]} expeditions"
    # Raids are ours, not catalog content
    if source in raid_names:
        return f"{raid_names[source]} raid"
    content = db.get(Content, source)
    return f"{content.name} expeditions" if content else source


def collection_view(
    db: Session, type_names: dict[str, str], raid_names: dict[str, str] | None = None
) -> dict:
    # Every trinket, found or not - Collections shows the unfound ones as silhouettes
    # with where they drop
    found = found_trinkets(db)
    owned = owned_trinkets(db)
    names = display_names()
    tiers = list(_rarities)
    items = []
    for trinket in sorted(
        _trinkets, key=lambda t: (tiers.index(t.rarity) if t.rarity in tiers else 0, t.name)
    ):
        f = found.get(trinket.id)
        first = None
        if f:
            content = db.get(Content, f.first_content_id)
            first = {
                "at": f.first_at,
                "finder": names.get(f.first_finder, f.first_finder),
                "activity": content.name if content else f.first_content_id,
            }
        items.append({
            **trinket_view(trinket),
            "sources": [f"Level {trinket.gift_level} gift"] if trinket.gift_level is not None
            else [_describe_source(db, s, type_names, raid_names or {}) for s in trinket.sources],
            "found": trinket.id in owned,
            "count": f.count if f else int(trinket.id in owned),
            "first_found": first,
        })
    return {
        "rarities": [{"id": r, "name": d.name, "color": d.color} for r, d in _rarities.items()],
        "trinkets": items,
        "found": sum(1 for i in items if i["found"]),
        "total": len(items),
    }


# Each companion's display: {companion_id: {"right": id, "left": id}}
DISPLAYS_KEY = "companion_displays"
SPOTS = ("right", "left")


def display_slots(bond: BondInfo) -> int:
    # One spot to start; prestiging the companion unlocks the left one
    return 2 if bond.prestige > 0 else 1


def display_for(companion_id: str, bond: BondInfo, owned: set[str]) -> dict[str, str | None]:
    # The saved display, minus anything no longer valid (a trinket removed from the
    # YAML, or a spot that isn't unlocked)
    saved = (get_preference(DISPLAYS_KEY) or {}).get(companion_id) or {}
    slots = display_slots(bond)
    out: dict[str, str | None] = {}
    for i, spot in enumerate(SPOTS):
        trinket_id = saved.get(spot)
        valid = i < slots and trinket_id in owned and trinket_by_id(trinket_id) is not None
        out[spot] = trinket_id if valid else None
    return out


class DisplayError(Exception):
    pass


def set_display(
    companion_id: str, spots: dict[str, str | None], bond: BondInfo, owned: set[str]
) -> dict[str, str | None]:
    unknown_spots = set(spots) - set(SPOTS)
    if unknown_spots:
        raise DisplayError(f"Unknown spot {sorted(unknown_spots)} (spots: right, left)")
    if spots.get("left") and display_slots(bond) < 2:
        raise DisplayError("The left spot unlocks when this companion is prestiged")
    chosen = [t for t in spots.values() if t]
    if len(chosen) != len(set(chosen)):
        raise DisplayError("A trinket can only go in one spot")
    for trinket_id in chosen:
        trinket = trinket_by_id(trinket_id)
        if trinket is None:
            raise DisplayError(f"Unknown trinket '{trinket_id}'")
        if trinket_id not in owned:
            raise DisplayError(f"You haven't found {trinket.name} yet")
    value = {spot: spots.get(spot) for spot in SPOTS}
    set_preference(DISPLAYS_KEY, {**(get_preference(DISPLAYS_KEY) or {}), companion_id: value})
    return value
