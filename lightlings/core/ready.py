from __future__ import annotations

import logging
import threading
from functools import cache

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from .catalog import Catalog, get_catalog, stored_catalog_hash, write_catalog
from .companion_state import ensure_equip_history
from .db import Base, init_db, session_scope, user_context
from .db.migrate import head_revision
from .matcher import run_matcher

logger = logging.getLogger(__name__)

# Gets one user's database ready: migrate, load the catalog if it changed,
# rematch, start the equip history. Cheap once a file is ready, so the web
# dependency and the scheduler call it before any work.

# user id -> (schema revision, catalog hash) the file was last made ready for
_ready: dict[str, tuple[str | None, str]] = {}
_locks: dict[str, threading.Lock] = {}
_locks_guard = threading.Lock()


@cache
def _head() -> str | None:
    return head_revision()


def _ready_key() -> tuple[str | None, str]:
    return (_head(), get_catalog().hash)


def is_ready(user_id: str) -> bool:
    return _ready.get(user_id) == _ready_key()


def forget_ready(user_id: str | None = None) -> None:
    # Next ensure_ready() does the work again (tests wipe the database under it)
    if user_id is None:
        _ready.clear()
    else:
        _ready.pop(user_id, None)


def lock_for(user_id: str) -> threading.Lock:
    with _locks_guard:
        return _locks.setdefault(user_id, threading.Lock())


def ensure_ready(user_id: str, *, rematch: bool = False) -> None:
    # rematch forces the matcher even if nothing changed, so a matcher fix
    # takes effect on restart
    if not rematch and is_ready(user_id):
        return
    with lock_for(user_id):
        if not rematch and is_ready(user_id):
            return  # another thread did it while we waited
        key = _ready_key()
        catalog = get_catalog()
        with user_context(user_id):
            init_db()
            with session_scope() as db:
                changed = stored_catalog_hash(db) != catalog.hash
                if changed:
                    stats = write_catalog(db, catalog)
                    logger.info(
                        "Catalog written: %d content items, %d goals",
                        stats.content, stats.goals,
                    )
            if changed or rematch:
                run_matcher()
            with session_scope() as db:
                ensure_equip_history(db)
        _ready[user_id] = key


def check_content(catalog: Catalog | None = None) -> None:
    # Cross-checks between separately loaded content (trinket sources and seal
    # objectives against the catalog, seals named by skins and auras). Runs once per
    # process, warnings only.
    from .expeditions import expedition_sources, get_expedition_rules
    from .trinkets import check_sources
    from .triumphs import check_objectives
    from .unlocks import check_seal_references

    check_seal_references()

    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    try:
        Base.metadata.create_all(engine)
        with Session(engine) as db:
            write_catalog(db, catalog or get_catalog())
            db.flush()
            rules = get_expedition_rules()
            check_sources(db, expedition_sources(rules))
            check_objectives(db)
    finally:
        engine.dispose()
