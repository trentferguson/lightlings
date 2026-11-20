from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from sqlalchemy import func
from sqlalchemy.orm import Session

from .bond import bonds
from .catalog import get_content_dir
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
from .trinkets import found_trinkets, trinket_by_id
from .wishes import GIFT_WISH_ID

logger = logging.getLogger(__name__)

# Triumphs: seals made of objectives. Complete every objective in a seal and you can
# wear its title. Seals live in content/triumphs/seals.yaml (its header lists the
# objective types).
#
# Progress is never stored - it's counted from your history each time, including
# history from before tracking. Only the title you're wearing is saved.


_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")

# Glyphs the app can draw on a seal's emblem
ICONS = {"moon", "heart", "flag", "gem"}

ObjectiveType = Literal[
    "goals", "bond", "prestige", "wishes", "bounties", "expeditions", "trinkets"
]

# What options each objective type takes: (allowed, required)
OPTIONS: dict[str, tuple[set[str], set[str]]] = {
    "goals": ({"kind", "variant"}, {"kind", "variant"}),
    "bond": ({"level"}, {"level"}),
    "prestige": (set(), set()),
    "wishes": (set(), set()),
    "bounties": (set(), set()),
    "expeditions": ({"kind", "success"}, set()),
    "trinkets": ({"rarity"}, set()),
}


class ObjectiveDef(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    description: str
    type: ObjectiveType
    # How many it takes (for bond, `level` is the target instead)
    count: int = 1
    kind: str | None = None
    variant: str | None = None
    level: int | None = None
    success: bool | None = None
    rarity: str | None = None

    @model_validator(mode="after")
    def _options_fit_the_type(self) -> ObjectiveDef:
        allowed, required = OPTIONS[self.type]
        given = {
            o for o in ("kind", "variant", "level", "success", "rarity")
            if getattr(self, o) is not None
        }
        if given - allowed:
            hint = ", ".join(sorted(allowed)) or "none"
            raise ValueError(
                f"'{self.name}': {self.type} objectives don't take {sorted(given - allowed)} "
                f"(options: {hint})"
            )
        if required - given:
            missing = sorted(required - given)
            raise ValueError(f"'{self.name}': {self.type} objectives need {missing}")
        if self.count < 1:
            raise ValueError(f"'{self.name}': count must be at least 1")
        return self

    @property
    def target(self) -> int:
        return self.level if self.type == "bond" else self.count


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

    @field_validator("icon")
    @classmethod
    def _icon(cls, value: str) -> str:
        if value not in ICONS:
            raise ValueError(f"unknown icon '{value}' (the app can draw: {sorted(ICONS)})")
        return value

    @field_validator("objectives")
    @classmethod
    def _has_objectives(cls, objectives: list[ObjectiveDef]) -> list[ObjectiveDef]:
        if not objectives:
            raise ValueError("a seal needs at least one objective")
        return objectives


_seals: list[SealDef] = []


def get_seals_path() -> Path:
    return get_content_dir() / "triumphs" / "seals.yaml"


def load_seals(path: Path | None = None) -> list[SealDef]:
    # One broken seal is logged and skipped, so a typo in a new seal never takes the
    # others down
    global _seals
    path = path or get_seals_path()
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
        if any(s.id == seal.id for s in loaded):
            logger.error("Skipping seal '%s': another seal already has that id", seal.id)
            continue
        loaded.append(seal)
    _seals = loaded
    logger.info("Seals loaded: %s", ", ".join(s.id for s in _seals) or "none")
    return _seals


def check_catalog(db: Session) -> None:
    # `goals` objectives name catalog kinds and variants, which load separately, so check
    # them once both are in. Just a warning - the objective can't be completed until
    # it's fixed.
    pairs = {
        (kind, variant)
        for kind, variant in db.query(Content.kind, Goal.variant).join(
            Goal, Goal.content_id == Content.id
        )
    }
    for seal in _seals:
        for o in seal.objectives:
            if o.type == "goals" and (o.kind, o.variant) not in pairs:
                logger.warning(
                    "Seal '%s' objective '%s': no catalog %s has a '%s' goal - "
                    "it can't be completed",
                    seal.id, o.name, o.kind, o.variant,
                )


def get_seals() -> list[SealDef]:
    return _seals


class _Facts:
    # Counts that objectives ask for, each worked out once per request
    def __init__(self, db: Session) -> None:
        self.db = db
        self._cache: dict[object, object] = {}

    def _once(self, key: object, compute: Callable[[], object]):
        if key not in self._cache:
            self._cache[key] = compute()
        return self._cache[key]

    def goals(self, kind: str, variant: str) -> int:
        # Different content with that goal complete. Implied completions are rows too, so a
        # solo flawless counts as a solo.
        return self._once(("goals", kind, variant), lambda: (
            self.db.query(func.count(func.distinct(Goal.content_id)))
            .join(Completion, Completion.goal_id == Goal.id)
            .join(Content, Content.id == Goal.content_id)
            .filter(Content.kind == kind, Goal.variant == variant)
            .scalar() or 0
        ))

    def best_bond(self) -> int:
        return self._once("bond", lambda: max(
            (b.best_level for b in bonds(self.db).values()), default=1
        ))

    def prestiges(self) -> int:
        return self._once("prestige", lambda: self.db.query(CompanionPrestige).count())

    def wishes(self) -> int:
        return self._once("wishes", lambda: (
            self.db.query(WishClaim).filter(WishClaim.wish_id != GIFT_WISH_ID).count()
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

    def trinkets(self, rarity: str | None) -> int:
        def count() -> int:
            found = found_trinkets(self.db)
            if rarity is None:
                return len(found)
            return sum(
                1 for tid in found if (t := trinket_by_id(tid)) is not None and t.rarity == rarity
            )
        return self._once(("trinkets", rarity), count)


def _progress(o: ObjectiveDef, facts: _Facts) -> int:
    match o.type:
        case "goals":
            return facts.goals(o.kind, o.variant)
        case "bond":
            return facts.best_bond()
        case "prestige":
            return facts.prestiges()
        case "wishes":
            return facts.wishes()
        case "bounties":
            return facts.bounties()
        case "expeditions":
            return facts.expeditions(o.kind, o.success)
        case "trinkets":
            return facts.trinkets(o.rarity)
    return 0


def seal_views(db: Session) -> list[dict]:
    facts = _Facts(db)
    views = []
    for seal in _seals:
        objectives = []
        for o in seal.objectives:
            # Capped at the target, so "31/25 wishes" reads "25/25"
            progress = min(_progress(o, facts), o.target)
            objectives.append({
                "name": o.name,
                "description": o.description,
                "progress": progress,
                "target": o.target,
                "complete": progress >= o.target,
            })
        done = sum(1 for o in objectives if o["complete"])
        views.append({
            "id": seal.id,
            "name": seal.name,
            "title": seal.title,
            "color": seal.color,
            "icon": seal.icon,
            "objectives": objectives,
            "completed": done,
            "total": len(objectives),
            "complete": done == len(objectives),
        })
    return views


# The seal whose title you're wearing: {"seal_id": ...}
TITLE_KEY = "title"


def title_view(seal: dict) -> dict:
    return {"seal_id": seal["id"], "title": seal["title"], "color": seal["color"],
            "icon": seal["icon"]}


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
