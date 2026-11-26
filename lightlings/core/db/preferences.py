from __future__ import annotations

import copy
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from .base import session_scope, utcnow
from .models import Preference

# Every preference row, while a preferences_snapshot() block is open
_snapshot: ContextVar[dict[str, dict] | None] = ContextVar("preferences_snapshot", default=None)


@contextmanager
def preferences_snapshot() -> Iterator[None]:
    # For code that reads many preferences (the companions list reads ~25): one query up
    # front instead of a session - a new SQLite connection - per read. Writes inside the
    # block update it too, so it never goes stale.
    with session_scope() as db:
        rows = {row.key: row.value for row in db.query(Preference)}
    token = _snapshot.set(rows)
    try:
        yield
    finally:
        _snapshot.reset(token)


def get_preference(key: str) -> dict | None:
    snapshot = _snapshot.get()
    if snapshot is not None:
        # A copy, like a fresh read: callers edit what they get and write it back
        return copy.deepcopy(snapshot.get(key))
    with session_scope() as db:
        row = db.get(Preference, key)
        return row.value if row else None


def set_preference(key: str, value: dict) -> None:
    with session_scope() as db:
        db.merge(Preference(key=key, value=value, updated_at=utcnow()))
    snapshot = _snapshot.get()
    if snapshot is not None:
        snapshot[key] = copy.deepcopy(value)
