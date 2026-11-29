from __future__ import annotations

from collections.abc import Container

from sqlalchemy.orm import Session

from .bond import BondInfo, bonds, record_equip
from .companions import Companion, get_companions
from .db import CompanionEquip
from .db.preferences import get_preference, set_preference
from .progress import current_level
from .unlocks import LazySeals

ACTIVE_KEY = "active_companion"
# Each companion's last chosen look, {companion_id: variant_id}, so swapping
# companions doesn't undo how you dressed them
LOOKS_KEY = "companion_looks"
# Every companion has its own colors, unlocked along with the companion
ORIGINAL_VARIANT = "original"


def variant_views(companion: Companion, bond: BondInfo, seals: Container[str]) -> list[dict]:
    # `seals`: the complete ones, for skins that need a seal
    variants = [{"id": ORIGINAL_VARIANT, "name": "Original", "bond_level": 1, "prestige": 0,
                 "seal": None, "unlock_label": None, "colors": {}, "animate": [],
                 "unlocked": True}]
    for v in companion.variants:
        variants.append({
            "id": v.id,
            "name": v.name,
            "colors": v.colors,
            "animate": [e.model_dump() for e in v.animate],
            **v.unlock_fields(),
            # Highest Bond ever reached, so prestiging (back to Bond 1) keeps skins
            "unlocked": v.met(bond.best_level, bond.prestige, seals),
        })
    return variants


def is_selectable(
    companion_id: str, variant_id: str, level: int, all_bonds: dict[str, BondInfo],
    seals: Container[str],
) -> bool:
    # Companions unlock by player level; their skins by the companion's Bond
    companion = next((c for c in get_companions() if c.id == companion_id), None)
    if companion is None or level < companion.unlock_level:
        return False
    return any(
        v["id"] == variant_id and v["unlocked"]
        for v in variant_views(companion, all_bonds[companion.id], seals)
    )


def active_selection(
    level: int, all_bonds: dict[str, BondInfo], seals: Container[str]
) -> dict | None:
    # The saved pick, unless it no longer exists or is locked (e.g. an account switch
    # dropped your level) - then the first unlocked companion
    saved = get_preference(ACTIVE_KEY)
    if saved and is_selectable(saved["companion_id"], saved["variant_id"], level, all_bonds,
                               seals):
        return saved
    # A locked color shouldn't cost you your companion - keep it, in its own colors
    if saved and is_selectable(saved["companion_id"], ORIGINAL_VARIANT, level, all_bonds,
                               seals):
        return {"companion_id": saved["companion_id"], "variant_id": ORIGINAL_VARIANT}
    first = next((c for c in get_companions() if level >= c.unlock_level), None)
    return {"companion_id": first.id, "variant_id": ORIGINAL_VARIANT} if first else None


def current_state(db: Session) -> tuple[int, dict[str, BondInfo], dict | None]:
    level = current_level(db).level
    all_bonds = bonds(db)
    # Seal progress is only worked out if the saved look turns out to need a seal
    return level, all_bonds, active_selection(level, all_bonds, LazySeals(db))


def ensure_equip_history(db: Session) -> None:
    # Bond credit needs to know who's equipped. With no history yet (fresh install, or
    # after an account switch), start it with the current pick.
    if db.query(CompanionEquip).first() is None:
        _, _, active = current_state(db)
        if active:
            record_equip(db, active["companion_id"])


def look_for(
    companion: Companion, bond: BondInfo, active: dict | None, seals: Container[str]
) -> str:
    # The look this companion wears when you pick it: whatever you last chose for it (if
    # that color is still unlocked), else its original colors. The active companion's
    # current look wins - it predates saved looks.
    if active and active["companion_id"] == companion.id:
        return active["variant_id"]
    look = (get_preference(LOOKS_KEY) or {}).get(companion.id, ORIGINAL_VARIANT)
    unlocked = {v["id"] for v in variant_views(companion, bond, seals) if v["unlocked"]}
    return look if look in unlocked else ORIGINAL_VARIANT


def set_active(db: Session, companion_id: str, variant_id: str) -> None:
    set_preference(ACTIVE_KEY, {"companion_id": companion_id, "variant_id": variant_id})
    set_preference(LOOKS_KEY, {**(get_preference(LOOKS_KEY) or {}), companion_id: variant_id})
    # Changing colors on the same companion isn't a new equip
    record_equip(db, companion_id)
