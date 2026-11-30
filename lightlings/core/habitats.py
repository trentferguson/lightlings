from __future__ import annotations

import logging
import re
from pathlib import Path

import yaml
from pydantic import BaseModel, field_validator

from .catalog import get_content_dir
from .db.preferences import get_preference, set_preference

logger = logging.getLogger(__name__)

# Habitats: the scene a companion lives in on Home (and in its Customize preview).
# Pure data - sky colors, glow, stars and optional scenery the app knows how to
# draw - so a new one is just YAML. They unlock by player level, and each companion
# remembers its own.

# Each companion's chosen habitat, {companion_id: habitat_id}
HABITATS_KEY = "companion_habitats"

# Scenery the app can draw on top of the sky (app/src/components/habitat-scene.tsx)
DECOR = {"skyline", "traveler", "motes", "snow", "lights", "rain", "bloom"}

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")


def _hex(value: str) -> str:
    if not _HEX.match(value):
        raise ValueError(f"'{value}' isn't a #RRGGBB or #RRGGBBAA color")
    return value.upper()


class HabitatDef(BaseModel):
    id: str
    name: str
    unlock_level: int = 1
    # Sky gradient, top to bottom. The last color should sit close to the card color
    # (#191C2B) so the scene fades into the card below it.
    sky: list[str]
    # Light pooled behind the companion, an optional second tint for its edge, and the
    # soft pool under its feet
    glow: str
    glow_secondary: str | None = None
    ground: str
    stars: str = "#DDE6FF"
    bright_stars: str = "#FFE7B0"
    star_opacity: float = 0.55
    decor: list[str] = []
    decor_color: str | None = None
    # Lit skyline windows cycle through these (the app's warm yellow when unset)
    window_colors: list[str] | None = None
    traveler_scale: float = 1.0

    @field_validator("sky")
    @classmethod
    def _sky(cls, colors: list[str]) -> list[str]:
        if len(colors) < 2:
            raise ValueError("sky needs at least two colors (top and bottom)")
        return [_hex(c) for c in colors]

    @field_validator("glow", "glow_secondary", "ground", "stars", "bright_stars", "decor_color")
    @classmethod
    def _color(cls, value: str | None) -> str | None:
        return _hex(value) if value is not None else None

    @field_validator("window_colors")
    @classmethod
    def _window_colors(cls, colors: list[str] | None) -> list[str] | None:
        if colors is not None and not colors:
            raise ValueError("window_colors needs at least one color (or leave it out)")
        return [_hex(c) for c in colors] if colors is not None else None

    @field_validator("traveler_scale")
    @classmethod
    def _traveler_scale(cls, scale: float) -> float:
        if not 0.5 <= scale <= 2:
            raise ValueError("traveler_scale must be between 0.5 and 2")
        return scale

    @field_validator("decor")
    @classmethod
    def _decor(cls, items: list[str]) -> list[str]:
        unknown = set(items) - DECOR
        if unknown:
            raise ValueError(f"unknown decor {sorted(unknown)} (the app can draw: {sorted(DECOR)})")
        if "lights" in items and "skyline" not in items:
            raise ValueError("lights hang on the skyline's roofs, so they need skyline too")
        return items


class HabitatList(BaseModel):
    habitats: list[HabitatDef]


_habitats: list[HabitatDef] = []


def get_habitats_path() -> Path:
    return get_content_dir() / "habitats" / "habitats.yaml"


def load_habitats(path: Path | None = None) -> list[HabitatDef]:
    global _habitats
    path = path or get_habitats_path()
    if not path.exists():
        logger.warning("No habitats at %s - companions keep the built-in night sky", path)
        _habitats = []
        return _habitats
    habitats = HabitatList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8"))).habitats
    ids = [h.id for h in habitats]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate habitat ids")
    if not any(h.unlock_level <= 1 for h in habitats):
        raise ValueError(
            f"{path.name}: needs at least one habitat with unlock_level 1 (the default)"
        )
    # Default first, then by unlock level
    _habitats = sorted(habitats, key=lambda h: h.unlock_level)
    logger.info("Habitats loaded: %s", ", ".join(ids))
    return _habitats


def get_habitats() -> list[HabitatDef]:
    return _habitats


def default_habitat() -> HabitatDef | None:
    return _habitats[0] if _habitats else None


def habitat_views(level: int) -> list[dict]:
    return [{**h.model_dump(), "unlocked": level >= h.unlock_level} for h in _habitats]


def habitat_for(companion_id: str, level: int) -> str | None:
    default = default_habitat()
    if default is None:
        return None
    chosen = (get_preference(HABITATS_KEY) or {}).get(companion_id)
    habitat = next((h for h in _habitats if h.id == chosen), None)
    return habitat.id if habitat and level >= habitat.unlock_level else default.id


class HabitatError(Exception):
    pass


def set_habitat(companion_id: str, habitat_id: str, level: int) -> None:
    habitat = next((h for h in _habitats if h.id == habitat_id), None)
    if habitat is None:
        raise HabitatError(f"Unknown habitat '{habitat_id}'")
    if level < habitat.unlock_level:
        raise HabitatError(f"{habitat.name} unlocks at level {habitat.unlock_level}")
    set_preference(HABITATS_KEY, {**(get_preference(HABITATS_KEY) or {}), companion_id: habitat_id})
