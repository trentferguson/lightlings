from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from lightlings.core.db import session_scope
from lightlings.core.triumphs import TitleError, current_title, seal_views, set_title
from lightlings.web.schemas import TitleView, TriumphsView

router = APIRouter()


@router.get("/triumphs", response_model=TriumphsView)
def get_triumphs() -> dict:
    with session_scope() as db:
        views = seal_views(db)
        return {"seals": views, "title": current_title(db, views)}


class TitleSelection(BaseModel):
    # None takes the title off
    seal_id: str | None = None


@router.put("/triumphs/title", response_model=TitleView | None)
def put_title(selection: TitleSelection) -> dict | None:
    with session_scope() as db:
        try:
            return set_title(db, selection.seal_id)
        except TitleError as exc:
            status = 404 if "Unknown" in str(exc) else 409
            raise HTTPException(status_code=status, detail=str(exc)) from None
