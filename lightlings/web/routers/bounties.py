from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from lightlings.core.bond import bonds
from lightlings.core.bounties import BountyClaimError, bounty_views, claim_bounty
from lightlings.core.companion_state import current_state
from lightlings.core.db import session_scope
from lightlings.web.schemas import BountiesView

router = APIRouter()


@router.get("/bounties", response_model=BountiesView)
def list_bounties() -> dict:
    with session_scope() as db:
        return bounty_views(db)


# Claim a completed bounty - its Bond XP goes to the companion equipped right now
@router.post("/bounties/{bounty_id}/claim")
def claim(bounty_id: str) -> dict:
    with session_scope() as db:
        _, bonds_before, active = current_state(db)
        if active is None:
            raise HTTPException(status_code=409, detail="No companion equipped")
        companion_id = active["companion_id"]
        try:
            claim_row = claim_bounty(db, bounty_id, companion_id)
        except BountyClaimError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        bond_after = bonds(db)[companion_id]

    # Before/after lets the app play a Bond level-up moment
    return {
        "companion_id": companion_id,
        "bond_xp": claim_row.bond_xp,
        "bond_before": asdict(bonds_before[companion_id]),
        "bond_after": asdict(bond_after),
    }
