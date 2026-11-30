from __future__ import annotations

import hashlib
import json
import logging
import re
import string
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import yaml
from PIL import Image
from pydantic import BaseModel, field_validator

from .catalog import get_content_dir
from .db.preferences import get_preference, set_preference
from .skin_effects import SkinEffect
from .traits import TraitDef, check_unique_ids
from .unlocks import Unlock

logger = logging.getLogger(__name__)

# One character per palette index; "." is transparent
INDEX_CHARS = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
TRANSPARENT = "."

# Frames with special meaning to the app. It also knows the optional blink and hop,
# and the mood poses sleep / happy.
REQUIRED_FRAMES = {"idle"}
DEFAULT_IDLE_MS = 550

_HEX = re.compile(r"^#[0-9A-Fa-f]{6}([0-9A-Fa-f]{2})?$")

# What companions can say, and the {placeholders} each kind of line may use
LINE_EVENTS: dict[str, set[str]] = {
    "completion": {"activity", "goal"},
    "personal_best": {"activity"},
    "solo_deathless": {"activity"},
    "solo": {"activity"},
    "deathless": {"activity"},
    "run": {"activity"},
    "perk": {"activity"},
    "wish_ready": set(),
    # {friend} is its closest expedition friend, who's out on one right now
    "friend_away": {"friend"},
    "idle": set(),
    "pet": set(),
    # Tapped while asleep (midnight - 6am)
    "asleep": set(),
    # Said from the corner of the Settings page
    "settings": set(),
}


def _validate_lines(lines: dict[str, list[str]]) -> dict[str, list[str]]:
    for event, entries in lines.items():
        if event not in LINE_EVENTS:
            expected = ", ".join(sorted(LINE_EVENTS))
            raise ValueError(f"unknown line event '{event}' (expected one of: {expected})")
        allowed = LINE_EVENTS[event]
        for line in entries:
            used = {name for _, name, _, _ in string.Formatter().parse(line) if name is not None}
            unknown = used - allowed
            if unknown:
                hint = ", ".join(f"{{{p}}}" for p in sorted(allowed)) or "none"
                raise ValueError(
                    f"line '{line}' uses {sorted(unknown)} - '{event}' lines can use: {hint}"
                )
    return lines


class VariantDef(Unlock):
    # Unlocks by this companion's own Bond (bond_level), prestiges and/or a seal
    id: str
    name: str
    # Original color -> replacement, e.g. "#FFFFFF": "#FFE9A8"
    colors: dict[str, str]
    # Makes it an animated skin (core/skin_effects.py)
    animate: list[SkinEffect] = []

    @field_validator("colors")
    @classmethod
    def _hex_colors(cls, colors: dict[str, str]) -> dict[str, str]:
        for original, replacement in colors.items():
            for value in (original, replacement):
                if not _HEX.match(value):
                    raise ValueError(f"'{value}' isn't a #RRGGBB or #RRGGBBAA color")
        return {_normalize(k): _normalize(v) for k, v in colors.items()}


class CompanionDef(BaseModel):
    name: str
    unlock_level: int = 1
    frame_size: tuple[int, int]
    frames: list[str]
    # The top-center of its head [x, y] in the first frame, where auras like the halo sit.
    # Left out, they use the middle of the sprite.
    head: tuple[int, int] | None = None
    # How long each idle frame shows, in ms: one number for all of them, or a list with one perframe
    idle_ms: int | list[int] = DEFAULT_IDLE_MS
    variants: list[VariantDef] = []
    traits: list[TraitDef] = []
    specialty: list[str] | Literal["any"] = []
    # Personality lines, mixed in with the shared ones in lines.yaml
    lines: dict[str, list[str]] = {}

    @field_validator("lines")
    @classmethod
    def _check_lines(cls, lines: dict[str, list[str]]) -> dict[str, list[str]]:
        return _validate_lines(lines)

    @field_validator("traits")
    @classmethod
    def _check_traits(cls, traits: list[TraitDef]) -> list[TraitDef]:
        for trait in traits:
            _validate_lines({"perk": trait.lines})
        return check_unique_ids(traits)

    @field_validator("idle_ms")
    @classmethod
    def _check_idle_ms(cls, idle_ms: int | list[int]) -> int | list[int]:
        values = [idle_ms] if isinstance(idle_ms, int) else idle_ms
        if not values or not all(80 <= ms <= 5000 for ms in values):
            raise ValueError("idle_ms must be between 80 and 5000 (ms)")
        return idle_ms


@dataclass
class Companion:
    id: str
    name: str
    unlock_level: int
    width: int
    height: int
    palette: list[str]
    # [{"name": "idle", "rows": ["..01..", ...]}, ...] in sheet order
    frames: list[dict]
    idle_ms: int | list[int] = DEFAULT_IDLE_MS
    head: tuple[int, int] | None = None
    variants: list[VariantDef] = field(default_factory=list)
    lines: dict[str, list[str]] = field(default_factory=dict)
    traits: list[TraitDef] = field(default_factory=list)
    specialty: list[str] | Literal["any"] = field(default_factory=list)

    @property
    def loves(self) -> str | None:
        # The picker chip: its signature trait's `loves`
        return next((t.loves for t in self.traits if t.loves), None)


def _normalize(color: str) -> str:
    color = color.upper()
    return color if len(color) == 9 else color + "FF"


def get_companions_dir() -> Path:
    return get_content_dir() / "companions"


def load_shared_lines(folder: Path) -> dict[str, list[str]]:
    path = folder / "lines.yaml"
    if not path.exists():
        return {}
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict) or not all(
            isinstance(v, list) and all(isinstance(s, str) for s in v) for v in raw.values()
        ):
            raise ValueError("expected 'event: [line, line, ...]' lists of text")
        return _validate_lines(raw)
    except Exception as exc:
        logger.error("Ignoring companions/lines.yaml: %s", exc)
        return {}


def _merge_lines(shared: dict[str, list[str]], own: dict[str, list[str]]) -> dict[str, list[str]]:
    events = shared.keys() | own.keys()
    return {event: shared.get(event, []) + own.get(event, []) for event in events}


def encode_frames(
    image: Image.Image, w: int, h: int, count: int, label: str
) -> tuple[list[str], list[list[str]]]:
    pixels = image.load()
    palette: list[str] = []
    index_of: dict[str, str] = {}
    frames = []
    for i in range(count):
        rows = []
        for y in range(h):
            row = []
            for x in range(i * w, (i + 1) * w):
                r, g, b, a = pixels[x, y]
                if a == 0:
                    row.append(TRANSPARENT)
                    continue
                color = f"#{r:02X}{g:02X}{b:02X}{a:02X}"
                if color not in index_of:
                    if len(palette) == len(INDEX_CHARS):
                        raise ValueError(
                            f"{label}: more than {len(INDEX_CHARS)} colors - reduce the palette"
                        )
                    index_of[color] = INDEX_CHARS[len(palette)]
                    palette.append(color)
                row.append(index_of[color])
            rows.append("".join(row))
        frames.append(rows)
    return palette, frames


def _load_one(folder: Path, shared_lines: dict[str, list[str]] | None = None) -> Companion:
    config_path, sheet_path = folder / "companion.yaml", folder / "sheet.png"
    if not config_path.exists() or not sheet_path.exists():
        raise ValueError(f"{folder.name}: needs both companion.yaml and sheet.png")

    config = CompanionDef.model_validate(yaml.safe_load(config_path.read_text(encoding="utf-8")))
    missing = REQUIRED_FRAMES - set(config.frames)
    if missing:
        raise ValueError(f"{folder.name}: frames must include {sorted(missing)}")
    idle_count = config.frames.count("idle")
    if isinstance(config.idle_ms, list) and len(config.idle_ms) != idle_count:
        raise ValueError(
            f"{folder.name}: idle_ms lists {len(config.idle_ms)} durations but there are "
            f"{idle_count} idle frames"
        )

    w, h = config.frame_size
    image = Image.open(sheet_path).convert("RGBA")
    expected = (w * len(config.frames), h)
    if image.size != expected:
        raise ValueError(
            f"{folder.name}: sheet.png is {image.size[0]}x{image.size[1]} but "
            f"{len(config.frames)} frames of {w}x{h} need {expected[0]}x{expected[1]}"
        )

    if config.head and not (0 <= config.head[0] < w and 0 <= config.head[1] < h):
        raise ValueError(f"{folder.name}: head {list(config.head)} is outside the {w}x{h} frame")

    palette, frame_rows = encode_frames(image, w, h, len(config.frames), folder.name)
    frames = [
        {"name": name, "rows": rows}
        for name, rows in zip(config.frames, frame_rows, strict=True)
    ]

    # Catch typos in variant color maps and animations
    for variant in config.variants:
        unused = set(variant.colors) - set(palette)
        for effect in variant.animate:
            unused |= effect.colors_used() - set(palette)
        if unused:
            raise ValueError(
                f"{folder.name}: variant '{variant.id}' uses colors not in sheet.png: "
                f"{sorted(unused)}"
            )

    return Companion(
        id=folder.name,
        name=config.name,
        unlock_level=config.unlock_level,
        width=w,
        height=h,
        palette=palette,
        frames=frames,
        idle_ms=config.idle_ms,
        head=config.head,
        variants=config.variants,
        lines=_merge_lines(shared_lines or {}, config.lines),
        traits=config.traits,
        specialty=config.specialty,
    )


_companions: list[Companion] = []
# Changes whenever any sprite or line does, so the app knows its downloaded copy is stale
_assets_version = ""


def assets_view(companion: Companion) -> dict:
    # What only changes with the content: the sprite and the speech lines (~95% of a
    # companion's API view), so the app downloads them once per version
    return {
        "width": companion.width,
        "height": companion.height,
        "palette": companion.palette,
        "frames": companion.frames,
        "idle_ms": companion.idle_ms,
        "head": list(companion.head) if companion.head else None,
        "lines": companion.lines,
    }


def assets_version() -> str:
    return _assets_version


def load_companions(folder: Path | None = None) -> list[Companion]:
    global _companions, _assets_version
    folder = folder or get_companions_dir()
    shared_lines = load_shared_lines(folder)
    loaded = []
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()) if folder.exists() else []:
        try:
            loaded.append(_load_one(sub, shared_lines))
        except Exception as exc:
            logger.error("Skipping companion '%s': %s", sub.name, exc)
    _companions = sorted(loaded, key=lambda c: (c.unlock_level, c.name))
    assets = json.dumps({c.id: assets_view(c) for c in _companions}, sort_keys=True)
    _assets_version = hashlib.sha256(assets.encode()).hexdigest()[:16]
    logger.info("Companions loaded: %s", ", ".join(c.id for c in _companions) or "none")
    return _companions


def get_companions() -> list[Companion]:
    return _companions


# Names you've given your companions, {companion_id: name}. The YAML `name` is the
# species ("Engram"); a renamed companion goes by its own name everywhere. Clearing
# it brings the species back.
NAMES_KEY = "companion_names"
MAX_NAME_LENGTH = 16


def display_names() -> dict[str, str]:
    custom = get_preference(NAMES_KEY) or {}
    return {c.id: custom.get(c.id) or c.name for c in _companions}


def display_name(companion: Companion) -> str:
    return (get_preference(NAMES_KEY) or {}).get(companion.id) or companion.name


class RenameError(Exception):
    pass


def set_name(companion: Companion, name: str | None) -> str:
    cleaned = " ".join((name or "").split())
    if len(cleaned) > MAX_NAME_LENGTH:
        raise RenameError(f"Names can be up to {MAX_NAME_LENGTH} characters")
    if any(unicodedata.category(ch).startswith("C") for ch in cleaned):
        raise RenameError("Names can't contain special characters")
    custom = dict(get_preference(NAMES_KEY) or {})
    if not cleaned or cleaned == companion.name:
        custom.pop(companion.id, None)
    else:
        custom[companion.id] = cleaned
    set_preference(NAMES_KEY, custom)
    return cleaned or companion.name
