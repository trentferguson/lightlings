from __future__ import annotations

import logging
from collections.abc import Container
from pathlib import Path

import yaml
from pydantic import BaseModel, field_validator

from .bond import BondInfo
from .catalog import get_content_dir
from .db.preferences import get_preference, set_preference
from .skin_effects import norm
from .unlocks import AccountUnlock

logger = logging.getLogger(__name__)

# Auras: an effect drawn around a companion (a halo, wisps...). Pure data naming a `kind`
# the app knows how to draw (app/src/lib/auras.ts), so a new aura of an existing kind is
# just YAML. They're account-wide: unlock one once and any companion can wear it, one at
# a time each.

# Each companion's aura, {companion_id: aura_id}; missing or None = no aura
AURAS_KEY = "companion_auras"

# What the app can draw. Keep in sync with AURA_KINDS in app/src/lib/auras.ts.
AURA_KINDS = {"halo"}


class AuraDef(AccountUnlock):
    id: str
    name: str
    description: str = ""
    kind: str
    # Optional colors for the kind to use instead of its own (each kind says what they
    # mean in app/src/lib/auras.ts)
    colors: list[str] = []

    @field_validator("kind")
    @classmethod
    def _kind(cls, kind: str) -> str:
        if kind not in AURA_KINDS:
            raise ValueError(f"unknown aura kind '{kind}' (the app can draw: {sorted(AURA_KINDS)})")
        return kind

    @field_validator("colors")
    @classmethod
    def _colors(cls, colors: list[str]) -> list[str]:
        return [norm(c) for c in colors]


class AuraList(BaseModel):
    auras: list[AuraDef]


_auras: list[AuraDef] = []


def get_auras_path() -> Path:
    return get_content_dir() / "auras" / "auras.yaml"


def load_auras(path: Path | None = None) -> list[AuraDef]:
    global _auras
    path = path or get_auras_path()
    if not path.exists():
        logger.info("No auras at %s", path)
        _auras = []
        return _auras
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    auras = AuraList.model_validate({"auras": raw.get("auras") or []}).auras
    ids = [a.id for a in auras]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path.name}: duplicate aura ids")
    _auras = auras
    logger.info("Auras loaded: %s", ", ".join(ids) or "none")
    return _auras


def get_auras() -> list[AuraDef]:
    return _auras


def aura_by_id(aura_id: str) -> AuraDef | None:
    return next((a for a in _auras if a.id == aura_id), None)


def account_standing(all_bonds: dict[str, BondInfo]) -> tuple[int, int]:
    # Auras are account-wide, so they read the best Bond and the most prestiges of any
    # one companion
    best = max((b.best_level for b in all_bonds.values()), default=1)
    prestige = max((b.prestige for b in all_bonds.values()), default=0)
    return best, prestige


def is_unlocked(aura: AuraDef, level: int, all_bonds: dict[str, BondInfo],
                seals: Container[str]) -> bool:
    best, prestige = account_standing(all_bonds)
    return aura.met(best, prestige, seals, level)


def aura_views(level: int, all_bonds: dict[str, BondInfo], seals: Container[str]) -> list[dict]:
    return [
        {
            "id": a.id,
            "name": a.name,
            "description": a.description,
            "kind": a.kind,
            "colors": a.colors,
            **a.unlock_fields(),
            "unlocked": is_unlocked(a, level, all_bonds, seals),
        }
        for a in _auras
    ]


def aura_for(companion_id: str, level: int, all_bonds: dict[str, BondInfo],
             seals: Container[str]) -> str | None:
    # Its aura, as long as it still exists and is still unlocked (an edited seal can lock
    # one again; it comes back once you've earned it)
    aura = aura_by_id((get_preference(AURAS_KEY) or {}).get(companion_id) or "")
    return aura.id if aura and is_unlocked(aura, level, all_bonds, seals) else None


class AuraError(Exception):
    pass


def set_aura(companion_id: str, aura_id: str | None, level: int,
             all_bonds: dict[str, BondInfo], seals: Container[str]) -> None:
    if aura_id is not None:
        aura = aura_by_id(aura_id)
        if aura is None:
            raise AuraError(f"Unknown aura '{aura_id}'")
        if not is_unlocked(aura, level, all_bonds, seals):
            raise AuraError(f"{aura.name} unlocks with {aura.unlock_label()}")
    set_preference(AURAS_KEY, {**(get_preference(AURAS_KEY) or {}), companion_id: aura_id})
