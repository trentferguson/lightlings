from __future__ import annotations

from fastapi import APIRouter

from lightlings.core.db import session_scope
from lightlings.core.expeditions import get_expedition_rules
from lightlings.core.trinkets import collection_view
from lightlings.web.schemas import CollectionView

router = APIRouter()


@router.get("/trinkets", response_model=CollectionView)
def get_collection() -> dict:
    rules = get_expedition_rules()
    type_names = {t.kind: t.name for t in rules.types} if rules else {}
    raid_names = {r.id: r.name for r in rules.raids} if rules else {}
    with session_scope() as db:
        return collection_view(db, type_names, raid_names)
