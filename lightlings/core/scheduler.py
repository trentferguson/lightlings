from __future__ import annotations

import logging
from datetime import datetime, timedelta

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.interval import IntervalTrigger

from .bungie_auth import DbTokenStore, get_bungie_client
from .config import AppConfig, load_config
from .db import LOCAL_USER, user_context
from .db.account import get_account
from .demo import is_demo_account
from .integrations.bungie_client import BungieAPIError
from .ready import ensure_ready
from .sync import SyncDisabledError, SyncInProgressError, run_sync

logger = logging.getLogger(__name__)

JOB_ID = "sync-job"

STARTUP_DELAY = timedelta(seconds=10)

_scheduler: BackgroundScheduler | None = None

# So an unlinked account logs once, not every 15 minutes
_last_skip_reason: str | None = None


def get_scheduler() -> BackgroundScheduler | None:
    return _scheduler


def _skip_reason() -> str | None:
    if get_bungie_client() is None:
        return "Bungie API not configured"
    if is_demo_account(get_account()):
        return "demo account (nothing to sync)"
    tokens = DbTokenStore().load()
    if tokens is None:
        return "no Bungie account linked"
    if not (tokens.access_valid or tokens.refresh_valid):
        return "Bungie tokens expired - run `python -m lightlings auth`"
    return None


def _run_scheduled_sync() -> None:
    # Threads get reused, so the user is set per run and reset afterwards
    try:
        ensure_ready(LOCAL_USER)
        with user_context(LOCAL_USER):
            _sync_current_user()
    except Exception:  # pragma: no cover
        logger.exception("Scheduled sync crashed")


def _sync_current_user() -> None:
    global _last_skip_reason

    reason = _skip_reason()
    if reason:
        if reason != _last_skip_reason:
            logger.warning("Skipping scheduled sync: %s", reason)
        _last_skip_reason = reason
        return
    _last_skip_reason = None

    try:
        result = run_sync()
        if result.newly_completed:
            logger.info("Scheduled sync found: %s", ", ".join(result.newly_completed))
    except (SyncInProgressError, SyncDisabledError) as exc:
        logger.info("Scheduled sync skipped: %s", exc)
    except BungieAPIError as exc:
        logger.warning("Scheduled sync failed: %s", exc)
    except Exception:  # pragma: no cover
        logger.exception("Scheduled sync crashed")


def start_sync_scheduler(config: AppConfig | None = None) -> BackgroundScheduler | None:
    global _scheduler

    if _scheduler and _scheduler.running:
        logger.info("Sync scheduler already running; reusing existing scheduler")
        return _scheduler

    config = config or load_config()
    minutes = config.sync_interval_minutes
    if minutes <= 0:
        logger.info("Sync scheduler disabled (LL_SYNC_INTERVAL_MINUTES=%s)", minutes)
        return None

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        _run_scheduled_sync,
        trigger=IntervalTrigger(minutes=minutes),
        id=JOB_ID,
        replace_existing=True,
        # Don't queue a second sync if one overruns
        coalesce=True,
        max_instances=1,
        next_run_time=datetime.now() + STARTUP_DELAY,
    )
    scheduler.start()

    logger.info("Sync scheduler started: every %s minute(s)", minutes)
    _scheduler = scheduler
    return scheduler


def stop_sync_scheduler() -> None:
    global _scheduler
    if _scheduler is None:
        return
    logger.info("Stopping sync scheduler")
    _scheduler.shutdown(wait=False)
    _scheduler = None


def next_sync_at() -> datetime | None:
    job = _scheduler.get_job(JOB_ID) if _scheduler else None
    return job.next_run_time if job else None
