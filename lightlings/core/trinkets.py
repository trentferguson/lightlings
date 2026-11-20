from __future__ import annotations

import logging
import random
import re
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import yaml
from PIL import Image
from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy.orm import Session

from .bond import BondInfo
from .catalog import get_content_dir
from .companions import display_names, encode_frames
from .db import Content, Expedition
from .db.preferences import get_preference, set_preference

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

# effect -> rarity -> allowed range. The loader only checks that the effect exists;
# tests/test_pricing.py holds shipped trinkets to the ranges.
ABILITY_EFFECTS: dict[str, dict[str, tuple[float, float]]] = {
    # Added to the success chance (the overall cap still applies)
    "success": {"rare": (0.02, 0.03), "legendary": (0.04, 0.05), "exotic": (0.06, 0.08)},
    "loot_chance": {"rare": (1.1, 1.15), "legendary": (1.15, 1.25), "exotic": (1.25, 1.35)},
    # Raises the expedition's rarity_boost by this share, like a specialist does
    "rarity_boost": {"rare": (0.1, 0.15), "legendary": (0.15, 0.25), "exotic": (0.25, 0.35)},
    # Shortens the trip by this share
    "faster": {"rare": (0.1, 0.1), "legendary": (0.15, 0.15), "exotic": (0.2, 0.25)},
}


class AbilityDef(BaseModel):
    name: str
    description: str
    # Only on these expedition kinds (expeditions.yaml types); empty = every one
    kinds: list[str] = []
    effect: dict[str, float]

    @model_validator(mode="after")
    def _one_known_effect(self) -> AbilityDef:
        if len(self.effect) != 1:
            raise ValueError(f"give exactly one effect (one of: {', '.join(ABILITY_EFFECTS)})")
        kind, value = next(iter(self.effect.items()))
        if kind not in ABILITY_EFFECTS:
            raise ValueError(
                f"unknown effect '{kind}' (expected one of: {', '.join(ABILITY_EFFECTS)})"
            )
        if kind == "loot_chance" and value <= 1:
            raise ValueError("loot_chance multiplies the drop chance, so it must be above 1")
        if kind == "faster" and not 0 < value < 1:
            raise ValueError("faster is a share of the trip, between 0 and 1")
        if value <= 0:
            raise ValueError(f"{kind} must be above 0 - an ability is a bonus")
        return self

    @property
    def effect_kind(self) -> str:
        return next(iter(self.effect))

    @property
    def value(self) -> float:
        return next(iter(self.effect.values()))

    def applies(self, expedition_kind: str) -> bool:
        return not self.kinds or expedition_kind in self.kinds

    def value_label(self) -> str:
        # How the app shows it: "+3%", "×1.2", "-25%"
        v = self.value
        if self.effect_kind == "loot_chance":
            return f"×{v:g}"
        sign = "-" if self.effect_kind == "faster" else "+"
        return f"{sign}{round(v * 100):g}%"


class TrinketDef(BaseModel):
    id: str
    name: str
    rarity: str
    flavor: str
    # "any", an expedition kind, or a content id
    sources: list[str] = [ANY]
    # Only trinkets of `ability_rarity` and up may have one
    ability: AbilityDef | None = None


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
    top_tier_bonus: float = 1.0,
) -> Trinket | None:
    # Picks which trinket a drop is (whether there is one is the caller's roll): a
    # rarity by weight, then a trinket of that rarity this destination can drop.
    # rarity_boost lifts each tier above the lowest by that factor per step, so dungeons
    # lean rarer than lost sectors. top_tier_bonus multiplies the top tier only
    # (bad-luck protection).
    tiers = list(_rarities)
    eligible = [t for t in _trinkets if can_drop(t, kind, content_id)]
    if not tiers or not eligible:
        return None
    weights = [_rarities[r].weight * rarity_boost**i for i, r in enumerate(tiers)]
    weights[-1] *= top_tier_bonus
    tier = rng.choices(range(len(tiers)), weights=weights)[0]

    by_tier = {r: [t for t in eligible if t.rarity == r] for r in tiers}
    # Nothing at that rarity here: step down to the nearest tier that has something,
    # else up
    order = list(range(tier, -1, -1)) + list(range(tier + 1, len(tiers)))
    for i in order:
        if by_tier[tiers[i]]:
            return rng.choice(by_tier[tiers[i]])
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
    }


def _describe_source(db: Session, source: str, type_names: dict[str, str]) -> str:
    if source == ANY:
        return "Any expedition"
    if source in type_names:
        return f"{type_names[source]} expeditions"
    content = db.get(Content, source)
    return f"{content.name} expeditions" if content else source


def collection_view(db: Session, type_names: dict[str, str]) -> dict:
    # Every trinket, found or not - Collections shows the unfound ones as silhouettes
    # with where they drop
    found = found_trinkets(db)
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
            "sources": [_describe_source(db, s, type_names) for s in trinket.sources],
            "found": f is not None,
            "count": f.count if f else 0,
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
