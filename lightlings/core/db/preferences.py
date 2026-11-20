from __future__ import annotations

from .base import session_scope, utcnow
from .models import Preference


def get_preference(key: str) -> dict | None:
    with session_scope() as db:
        row = db.get(Preference, key)
        return row.value if row else None


def set_preference(key: str, value: dict) -> None:
    with session_scope() as db:
        db.merge(Preference(key=key, value=value, updated_at=utcnow()))
