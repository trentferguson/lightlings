from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, HTTPException

from lightlings.core.bond import bonds
from lightlings.core.companion_state import current_state
from lightlings.core.db import session_scope
from lightlings.core.wishes import WishClaimError, claim_wish, wish_view
from lightlings.web.schemas import WishGrantResponse, WishStateView

router = APIRouter()


@router.get("/wish", response_model=WishStateView)
def current_wish() -> dict:
    with session_scope() as db:
        return wish_view(db)


# Grant the current wish - its Bond goes to the companion equipped right now -
# and get the next wish back in the same response
@router.post("/wish/grant", response_model=WishGrantResponse)
def grant() -> dict:
    with session_scope() as db:
        _, bonds_before, active = current_state(db)
        if active is None:
            raise HTTPException(status_code=409, detail="No companion equipped")
        companion_id = active["companion_id"]
        try:
            claim = claim_wish(db, companion_id)
        except WishClaimError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        bond_after = bonds(db)[companion_id]
        next_state = wish_view(db)

    # Before/after lets the app play a Bond level-up moment
    return {
        "companion_id": companion_id,
        "bond_xp": claim.bond_xp,
        "bond_before": asdict(bonds_before[companion_id]),
        "bond_after": asdict(bond_after),
        "next": next_state,
    }
