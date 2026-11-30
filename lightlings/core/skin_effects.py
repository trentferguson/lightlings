from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Animated skins: a skin's `animate:` list, each entry one effect from this menu. The app
# plays them (app/src/lib/skin-animation.ts) by changing colors over time, never pixels,
# so any companion can have one without new art. Colors are named by their color in
# sheet.png, like a skin's `colors`; an effect starts from the skin's own color for each.
# Effects run in list order, each on top of the last.

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")

Ms = Annotated[int, Field(ge=80, le=60_000)]
Offset = Annotated[int, Field(ge=0, le=60_000)]


def norm(color: str) -> str:
    if not _HEX.match(color):
        raise ValueError(f"'{color}' isn't a #RRGGBB or #RRGGBBAA color")
    color = color.upper()
    return color if len(color) == 9 else color + "FF"


def _norm_map(colors: dict[str, str]) -> dict[str, str]:
    return {norm(k): norm(v) for k, v in colors.items()}


def _norm_lists(colors: dict[str, list[str]]) -> dict[str, list[str]]:
    out = {}
    for k, values in colors.items():
        if len(values) < 2:
            raise ValueError(f"'{k}' needs at least two colors to move between")
        out[norm(k)] = [norm(v) for v in values]
    return out


class _Effect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    def colors_used(self) -> set[str]:
        # The sheet colors it names, checked against the sprite's palette on load
        return set()


class Pulse(_Effect):
    # Eases from the skin's color to `to` and back
    kind: Literal["pulse"]
    to: dict[str, str]
    ms: Ms = 1400
    # Each listed color starts this much later than the one before: a wave across them
    stagger_ms: Offset = 0

    @field_validator("to")
    @classmethod
    def _to(cls, v: dict[str, str]) -> dict[str, str]:
        return _norm_map(v)

    def colors_used(self) -> set[str]:
        return set(self.to)


class Cycle(_Effect):
    # Steps through a list of colors, fading between them
    kind: Literal["cycle"]
    colors: dict[str, list[str]]
    # How long each color holds, fade included
    ms: Ms = 1500
    fade_ms: Offset = 300
    stagger_ms: Offset = 0

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        return _norm_lists(v)

    @model_validator(mode="after")
    def _fade_fits(self) -> Cycle:
        if self.fade_ms > self.ms:
            raise ValueError("fade_ms can't be longer than ms")
        return self

    def colors_used(self) -> set[str]:
        return set(self.colors)


class Shimmer(_Effect):
    # A glint of `color` sweeps through `order` (e.g. light facet to dark), then rests
    kind: Literal["shimmer"]
    order: list[str] = Field(min_length=1)
    color: str = "#FFFFFF"
    every_ms: Ms = 2600
    ms: Ms = 1400
    strength: float = Field(0.8, gt=0, le=1)

    @field_validator("order")
    @classmethod
    def _order(cls, v: list[str]) -> list[str]:
        return [norm(c) for c in v]
    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return norm(v)

    @model_validator(mode="after")
    def _sweep_fits(self) -> Shimmer:
        if self.ms > self.every_ms:
            raise ValueError("the sweep (ms) can't be longer than every_ms")
        return self

    def colors_used(self) -> set[str]:
        return set(self.order)


class Flash(_Effect):
    # Every so often, `colors` (all of them if left out) flash to `color`
    kind: Literal["flash"]
    color: str = "#FFFFFF"
    colors: list[str] | None = None
    every_ms: Ms = 3000
    ms: Ms = 80
    times: int = Field(1, ge=1, le=4)

    @field_validator("color")
    @classmethod
    def _color(cls, v: str) -> str:
        return norm(v)
    @field_validator("colors")
    @classmethod
    def _colors(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else [norm(c) for c in v]

    @model_validator(mode="after")
    def _flashes_fit(self) -> Flash:
        if self.ms * self.times * 2 > self.every_ms:
            raise ValueError("the flashes (ms x times, with gaps) don't fit in every_ms")
        return self

    def colors_used(self) -> set[str]:
        return set(self.colors or [])


class Flicker(_Effect):
    # Wanders unevenly between the listed colors, like a flame
    kind: Literal["flicker"]
    colors: dict[str, list[str]]
    speed: float = Field(1.0, gt=0, le=5)

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: dict[str, list[str]]) -> dict[str, list[str]]:
        return _norm_lists(v)

    def colors_used(self) -> set[str]:
        return set(self.colors)


class Hue(_Effect):
    # Turns the hue of `colors` (all of them if left out) around the color wheel
    kind: Literal["hue"]
    colors: list[str] | None = None
    # One full turn
    ms: Ms = 6000
    # Degrees each listed color runs ahead of the one before
    spread: float = Field(25, ge=0, le=180)
    # 1 = the full turn; lower keeps it closer to the skin's own colors (a sheen)
    strength: float = Field(1.0, gt=0, le=1)

    @field_validator("colors")
    @classmethod
    def _colors(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else [norm(c) for c in v]

    def colors_used(self) -> set[str]:
        return set(self.colors or [])


SkinEffect = Annotated[Pulse | Cycle | Shimmer | Flash | Flicker | Hue, Field(discriminator="kind")]

# Keep in sync with app/src/lib/skin-animation.ts
EFFECT_KINDS = {"pulse", "cycle", "shimmer", "flash", "flicker", "hue"}
