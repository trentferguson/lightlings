from __future__ import annotations

from fastapi import APIRouter, HTTPException

from lightlings.core.db import session_scope
from lightlings.core.progress import get_content, list_content
from lightlings.web.schemas import ContentView

router = APIRouter()


# Every content item with its goals and completion state, e.g. ?kind=dungeon
@router.get("/content", response_model=list[ContentView])
def content_list(kind: str | None = None) -> list[dict]:
    with session_scope() as db:
        return list_content(db, kind)


@router.get("/content/{content_id}", response_model=ContentView)
def content_detail(content_id: str) -> dict:
    with session_scope() as db:
        view = get_content(db, content_id)
    if view is None:
        raise HTTPException(status_code=404, detail=f"Unknown content '{content_id}'")
    return view
