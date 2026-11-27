from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel

from lightlings.core.bond import BondInfo, PrestigeError, prestige, run_awards
from lightlings.core.companion_state import (
    ORIGINAL_VARIANT,
    current_state,
    is_selectable,
    look_for,
    set_active,
    variant_views,
)
from lightlings.core.companions import (
    MAX_NAME_LENGTH,
    Companion,
    RenameError,
    assets_version,
    assets_view,
    display_name,
    display_names,
    get_companions,
    set_name,
)
from lightlings.core.db import session_scope
from lightlings.core.db.preferences import preferences_snapshot
from lightlings.core.expeditions import away_until, friends_of, shared_trips
from lightlings.core.habitats import HabitatError, habitat_for, habitat_views, set_habitat
from lightlings.core.traits import TraitDef
from lightlings.core.trinkets import (
    DisplayError,
    display_for,
    display_slots,
    found_trinkets,
    set_display,
    trinket_by_id,
    trinket_view,
)
from lightlings.web.schemas import BondLogEntry, PrestigeResponse

router = APIRouter()


class ActiveSelection(BaseModel):
    companion_id: str
    # Omit to put the companion back in whatever look you last chose for it
    variant_id: str | None = None


def _display_view(display: dict[str, str | None]) -> dict:
    # Spot -> the trinket's full view (sprite included, so Home can draw it), or None
    out = {}
    for spot, trinket_id in display.items():
        trinket = trinket_by_id(trinket_id) if trinket_id else None
        out[spot] = trinket_view(trinket) if trinket else None
    return out


def _trait_view(trait: TraitDef, bond: BondInfo) -> dict:
    return {
        "id": trait.id,
        "name": trait.name,
        "description": trait.description,
        "icon": trait.icon,
        # When it acts: "run" (Bond from runs) - more hooks later
        "hook": trait.hook,
        "value_label": trait.value_label(),
        "min_bond": trait.min_bond,
        "prestige": trait.prestige,
        "unlocked": trait.unlocked(bond.best_level, bond.prestige),
        "lines": trait.lines,
    }


def _view(
    companion: Companion, level: int, bond: BondInfo, active: dict | None,
    away: datetime | None, owned: set[str], name: str, friends: list[dict],
) -> dict:
    return {
        "id": companion.id,
        "name": name,
        "species": companion.name,
        "unlock_level": companion.unlock_level,
        "unlocked": level >= companion.unlock_level,
        "bond": asdict(bond),
        "variants": variant_views(companion, bond),
        # Its traits, in YAML order (the first is its signature), each with whether it's
        # unlocked yet - locked ones show on Customize as something to aim for
        "traits": [_trait_view(t, bond) for t in companion.traits],
        "loves": companion.loves,
        "specialty": companion.specialty,
        "look": look_for(companion, bond, active),
        "habitat": habitat_for(companion.id, level),
        # When it's back from an expedition (UTC, "Z"), or None if it's home. Away companions
        # can't be equipped.
        "away_until": away.isoformat() + "Z" if away else None,
        # Trinkets it shows off in its habitat: {"right": trinket | None, "left": ...}. One
        # spot to start; prestiging unlocks the left one.
        "display": _display_view(display_for(companion.id, bond, owned)),
        "display_slots": display_slots(bond),
        # Who it's been on expeditions with, closest first (the first is its best friend)
        "friends": friends,
    }


# assets=false leaves out the sprites and speech lines (~95% of the response): the app
# downloads them once from /companions/assets and again only when `assets_version`
# changes. They stay in by default for app builds from before that.
@router.get("/companions")
def list_companions(assets: bool = True) -> dict:
    with preferences_snapshot():
        with session_scope() as db:
            level, all_bonds, active = current_state(db)
            away = away_until(db)
            owned = set(found_trinkets(db))
            trips = shared_trips(db)
        names = display_names()
        views = []
        for c in get_companions():
            view = _view(c, level, all_bonds[c.id], active, away.get(c.id), owned, names[c.id],
                         friends_of(c.id, trips))
            views.append({**view, **assets_view(c)} if assets else view)
        return {
            "level": level,
            "active": active,
            "companions": views,
            "assets_version": assets_version(),
            "max_name_length": MAX_NAME_LENGTH,
            "habitats": habitat_views(level),
        }


# Every companion's sprite (size, palette, frames, idle timing) and speech lines, by id.
# Only changes with the content, so the app keeps it until `version` does.
@router.get("/companions/assets")
def companion_assets() -> dict:
    return {
        "version": assets_version(),
        "companions": {c.id: assets_view(c) for c in get_companions()},
    }


class HabitatSelection(BaseModel):
    habitat_id: str


@router.put("/companions/{companion_id}/habitat")
def put_habitat(companion_id: str, selection: HabitatSelection) -> dict:
    if not any(c.id == companion_id for c in get_companions()):
        raise HTTPException(status_code=404, detail=f"Unknown companion '{companion_id}'")
    with session_scope() as db:
        level, _, _ = current_state(db)
    try:
        set_habitat(companion_id, selection.habitat_id, level)
    except HabitatError as exc:
        status = 404 if "Unknown" in str(exc) else 409
        raise HTTPException(status_code=status, detail=str(exc)) from None
    return {"companion_id": companion_id, "habitat_id": selection.habitat_id}


class DisplaySelection(BaseModel):
    # Trinket ids; None empties the spot. "left" needs a prestiged companion.
    right: str | None = None
    left: str | None = None


def _known_companion(companion_id: str) -> Companion:
    companion = next((c for c in get_companions() if c.id == companion_id), None)
    if companion is None:
        raise HTTPException(status_code=404, detail=f"Unknown companion '{companion_id}'")
    return companion


@router.put("/companions/{companion_id}/display")
def put_display(companion_id: str, selection: DisplaySelection) -> dict:
    _known_companion(companion_id)
    with session_scope() as db:
        _, all_bonds, _ = current_state(db)
        owned = set(found_trinkets(db))
    try:
        display = set_display(companion_id, selection.model_dump(), all_bonds[companion_id], owned)
    except DisplayError as exc:
        status = 404 if "Unknown" in str(exc) else 409
        raise HTTPException(status_code=status, detail=str(exc)) from None
    return {"companion_id": companion_id, "display": _display_view(display)}


class NameSelection(BaseModel):
    # None or blank goes back to its species name
    name: str | None = None


@router.put("/companions/{companion_id}/name")
def put_name(companion_id: str, selection: NameSelection) -> dict:
    companion = _known_companion(companion_id)
    try:
        name = set_name(companion, selection.name)
    except RenameError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    return {"companion_id": companion_id, "name": name, "species": companion.name}


@router.post("/companions/{companion_id}/prestige", response_model=PrestigeResponse)
def post_prestige(companion_id: str) -> dict:
    # Max Bond -> hearts start over at 1 (skins stay); the first one unlocks the second
    # display spot
    _known_companion(companion_id)
    with session_scope() as db:
        _, all_bonds, _ = current_state(db)
        before = all_bonds[companion_id]
        try:
            after = prestige(db, companion_id)
        except PrestigeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
    return {
        "companion_id": companion_id,
        "bond_before": asdict(before),
        "bond_after": asdict(after),
    }


@router.get("/bond/log", response_model=list[BondLogEntry])
def bond_log(
    companion_id: str | None = None, limit: int = Query(20, ge=1, le=100)
) -> list[dict]:
    # Recent runs that earned Bond, newest first, with the math shown
    with session_scope() as db:
        awards = run_awards(db)
    if companion_id:
        awards = [a for a in awards if a.companion_id == companion_id]
    return [
        {
            **asdict(a),
            "modifiers": [{"label": label, "factor": factor} for label, factor in a.modifiers],
        }
        for a in reversed(awards[-limit:])
    ]


@router.put("/companions/active")
def put_active(selection: ActiveSelection) -> dict:
    companion = next((c for c in get_companions() if c.id == selection.companion_id), None)
    if companion is None:
        raise HTTPException(status_code=404, detail=f"Unknown companion '{selection.companion_id}'")
    known_variants = {ORIGINAL_VARIANT} | {v.id for v in companion.variants}
    if selection.variant_id is not None and selection.variant_id not in known_variants:
        raise HTTPException(status_code=404, detail=f"Unknown color '{selection.variant_id}'")

    with session_scope() as db:
        level, all_bonds, active = current_state(db)
        if companion.id in away_until(db):
            raise HTTPException(
                status_code=409, detail=f"{display_name(companion)} is away on an expedition"
            )
        variant_id = selection.variant_id or look_for(companion, all_bonds[companion.id], active)
        if not is_selectable(selection.companion_id, variant_id, level, all_bonds):
            raise HTTPException(
                status_code=409, detail="That companion or color isn't unlocked yet"
            )
        set_active(db, selection.companion_id, variant_id)
    return {"active": {"companion_id": selection.companion_id, "variant_id": variant_id}}
