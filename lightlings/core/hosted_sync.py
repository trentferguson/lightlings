from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger
from sqlalchemy import or_

from .bungie_auth import DbTokenStore, get_bungie_client
from .config import load_config
from .db import user_context, utcnow
from .db.shared import User, shared_session_scope
from .db.users import open_user_database
from .demo import DEMO_MEMBERSHIP_ID
from .integrations.bungie_client import BungieAPIError, BungieAuthError
from .ready import ensure_ready
from .sync import SyncDisabledError, SyncInProgressError, begin_sync, continue_sync
from .sync_worker import WORKERS, mark_reauth_required, pool

logger = logging.getLogger(__name__)

# Hosted background sync (docs/hosting-review.md B2 and section 5). Every minute a tick
# reads who's due from shared.sqlite and hands them to the background pool. How often
# someone syncs depends on when they last opened the app:
#   within a day: every LL_SYNC_INTERVAL_MINUTES (15); a week: hourly; a month: daily;
#   longer: paused until they open the app again (that refreshes last_seen_at).
# Pausing loses nothing: Bungie keeps the activity history, and Bond, wishes and
# bounties are computed from it when viewed.

TICK = timedelta(minutes=1)
PAUSE_AFTER = timedelta(days=30)

_in_flight: set[str] = set()
_in_flight_guard = threading.Lock()
_scheduler: BackgroundScheduler | None = None


def sync_interval(last_seen_at: datetime, now: datetime) -> timedelta | None:
    # None = paused
    idle = now - last_seen_at
    if idle < timedelta(days=1):
        return timedelta(minutes=max(load_config().sync_interval_minutes, 1))
    if idle < timedelta(days=7):
        return timedelta(hours=1)
    if idle < PAUSE_AFTER:
        return timedelta(days=1)
    return None


def in_flight() -> int:
    with _in_flight_guard:
        return len(_in_flight)


def is_in_flight(user_id: str) -> bool:
    # Picked by a tick: covers opening their file, before the sync itself is claimed
    with _in_flight_guard:
        return user_id in _in_flight


def tick(now: datetime | None = None, run: Callable[[str], object] | None = None) -> list[str]:
    # -> the users handed off this tick. `run` is for tests (default: the background pool)
    now = now or utcnow()
    with _in_flight_guard:
        busy = set(_in_flight)
    free = WORKERS - len(busy)
    if free <= 0:
        return []

    picked: list[str] = []
    with shared_session_scope() as db:
        due = (
            db.query(User)
            .filter(
                User.deleted_at.is_(None),
                User.reauth_required_at.is_(None),
                User.schema_error.is_(None),
                # The App Review demo account (core/signin.py review_signin) has nothing to sync
                User.bungie_membership_id != DEMO_MEMBERSHIP_ID,
                User.last_seen_at > now - PAUSE_AFTER,
                or_(User.next_sync_at.is_(None), User.next_sync_at <= now),
            )
            # Never-synced (NULL) first, then whoever has waited longest
            .order_by(User.next_sync_at.is_not(None), User.next_sync_at)
            .limit(free + len(busy))
            .all()
        )
        for user in due:
            if user.id in busy or len(picked) >= free:
                continue
            interval = sync_interval(user.last_seen_at, now)
            if interval is None:
                continue
            # Booked before it runs, so the next tick doesn't pick them again
            user.next_sync_at = now + interval
            picked.append(user.id)

    with _in_flight_guard:
        _in_flight.update(picked)
    for user_id in picked:
        if run is None:
            pool("background").submit(sync_user, user_id)
        else:
            run(user_id)
    return picked


def sync_user(user_id: str) -> None:
    # One scheduled sync, on a background worker. Never raises.
    try:
        open_user_database(user_id)
        ensure_ready(user_id)
        with user_context(user_id):
            tokens = DbTokenStore().load()
            if tokens is None or not (tokens.access_valid or tokens.refresh_valid):
                mark_reauth_required(user_id)
                return
            continue_sync(begin_sync(get_bungie_client(background=True)))
    except (SyncInProgressError, SyncDisabledError):
        pass  # they tapped "Sync now" first, or it's a demo account
    except BungieAuthError as exc:
        logger.warning("Scheduled sync for %s: Bungie login no longer works: %s",
                       user_id[:8], exc)
        mark_reauth_required(user_id)
    except BungieAPIError as exc:
        logger.warning("Scheduled sync for %s failed: %s", user_id[:8], exc)
    except Exception:
        logger.exception("Scheduled sync for %s crashed", user_id[:8])
    finally:
        with _in_flight_guard:
            _in_flight.discard(user_id)


def _safe_tick() -> None:
    try:
        tick()
    except Exception:  # pragma: no cover
        logger.exception("Background sync tick crashed")


def _safe_cleanup() -> None:
    from .account_deletion import daily_cleanup

    try:
        deleted = daily_cleanup()
        if deleted:
            logger.info("Daily cleanup deleted %d account(s)", len(deleted))
    except Exception:  # pragma: no cover
        logger.exception("Daily account cleanup crashed")


def start_hosted_scheduler() -> BackgroundScheduler | None:
    global _scheduler
    if load_config().sync_interval_minutes <= 0:
        logger.info("Background sync disabled (LL_SYNC_INTERVAL_MINUTES=0)")
        return None
    if _scheduler and _scheduler.running:
        return _scheduler
    scheduler = BackgroundScheduler()
    scheduler.add_job(_safe_tick, trigger=IntervalTrigger(seconds=TICK.total_seconds()),
                      id="hosted-sync-tick", coalesce=True, max_instances=1)
    # Unfinished deletions and accounts unopened for a year (core/account_deletion.py)
    scheduler.add_job(_safe_cleanup, trigger=IntervalTrigger(hours=24),
                      id="hosted-account-cleanup", coalesce=True, max_instances=1,
                      next_run_time=datetime.now() + timedelta(minutes=5))
    scheduler.start()
    logger.info("Background sync started (tick every %ds)", TICK.total_seconds())
    _scheduler = scheduler
    return scheduler


def stop_hosted_scheduler() -> None:
    global _scheduler
    if _scheduler is not None:
        _scheduler.shutdown(wait=False)
        _scheduler = None


def hosted_scheduler_running() -> bool:
    return bool(_scheduler and _scheduler.running)
