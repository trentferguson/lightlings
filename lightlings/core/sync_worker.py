from __future__ import annotations

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from datetime import timedelta

from .config import load_config
from .db import SyncRun, current_user_id, session_scope, user_context, utcnow
from .integrations.bungie_client import BungieAPIError, BungieAuthError
from .sync import PendingSync, SyncDisabledError, SyncInProgressError, begin_sync, continue_sync

logger = logging.getLogger(__name__)

# Runs syncs off the request thread: "Sync now" answers at once with the run, and the
# app polls it (GET /api/sync/runs/{id}). One path for every sync, first or not, so a
# slow Bungie day never hits the app's request timeout.

WORKERS = 4
# Tapping "Sync now" again this soon after a good sync just returns that sync
RECENT_ENOUGH = timedelta(seconds=60)

_pools: dict[str, ThreadPoolExecutor] = {}
_pools_guard = threading.Lock()


def pool(kind: str) -> ThreadPoolExecutor:
    # Created on first use, not at import. "now" and "background" are separate pools, so
    # a backlog of scheduled syncs can't make a player's tap wait for a thread.
    with _pools_guard:
        executor = _pools.get(kind)
        if executor is None:
            executor = ThreadPoolExecutor(WORKERS, thread_name_prefix=f"sync-{kind}")
            _pools[kind] = executor
        return executor


def shutdown_pools() -> None:
    with _pools_guard:
        pools = list(_pools.values())
        _pools.clear()
    for executor in pools:
        # A sync cut off here leaves a "running" row, which goes stale and stops blocking
        executor.shutdown(wait=False, cancel_futures=True)


@dataclass
class SyncStart:
    run_id: int
    # False: an existing run came back (one already running, or one that just finished)
    started: bool
    future: Future | None = None


def start_sync_now() -> SyncStart:
    # In the current user's context (the web request's)
    with session_scope() as db:
        last = db.query(SyncRun).order_by(SyncRun.id.desc()).first()
        last_id = last.id if last is not None else None
        if (
            last is not None
            and last.status in ("success", "partial")
            and last.finished_at is not None
            and utcnow() - last.finished_at < RECENT_ENOUGH
        ):
            return SyncStart(last.id, started=False)
    try:
        pending = begin_sync()
    except SyncInProgressError as exc:
        if exc.run_id is not None:
            return SyncStart(exc.run_id, started=False)
        raise
    except SyncDisabledError:
        # Demo: nothing to fetch, so the last run stands in and the app's sync just finishes
        if last_id is None:
            raise
        return SyncStart(last_id, started=False)
    future = pool("now").submit(finish_in_background, current_user_id(), pending)
    return SyncStart(pending.result.run_id, started=True, future=future)


def finish_in_background(user_id: str, pending: PendingSync) -> None:
    # A worker thread starts with no user: enter theirs, and never let an exception
    # escape (nothing would see it; the run row records the outcome for the app)
    try:
        with user_context(user_id):
            continue_sync(pending)
    except BungieAuthError as exc:
        logger.warning("Sync for %s: Bungie login no longer works: %s", user_id[:8], exc)
        mark_reauth_required(user_id)
    except BungieAPIError as exc:
        logger.warning("Sync for %s failed: %s", user_id[:8], exc)
    except Exception:
        logger.exception("Sync for %s crashed", user_id[:8])


def mark_reauth_required(user_id: str) -> None:
    # Hosted: stop scheduling them until they sign in again (self-host has no shared DB;
    # the CLI's `auth` fixes it there)
    if not load_config().hosted:
        return
    from .db.shared import User, shared_session_scope

    with shared_session_scope() as db:
        user = db.get(User, user_id)
        if user is not None and user.reauth_required_at is None:
            user.reauth_required_at = utcnow()
