from __future__ import annotations

import logging
import time
from datetime import datetime, timedelta

from .db import utcnow
from .db.context import forget_database
from .db.shared import User, shared_session_scope
from .db.users import user_database_path
from .hosted_sync import is_in_flight
from .ready import forget_ready, lock_for
from .sessions import end_all_sessions
from .sync import sync_in_progress
from .sync_worker import pool

logger = logging.getLogger(__name__)

# Hosted account deletion (docs/hosting-review.md S5). The order matters: a sync still
# running when the file goes would re-create it on its next write (SQLite makes a new
# file on connect). So:
#   1. mark the user deleted: auth, sign-in and the scheduler all refuse them from here
#   2. end their sessions
#   3. wait for any sync of theirs to finish
#   4. delete their files and forget the cached engine
#   5. (backups, once Phase D has them)
#   6. delete the user row
# Steps 1-2 happen in the request, so the player is gone at once; 3-6 finish in the
# background. The daily cleanup finishes any that didn't (a sync that wouldn't stop, a
# locked file) and removes accounts nobody has opened in a year.

WAIT_FOR_SYNC = timedelta(minutes=5)
POLL = 0.5
# No email address to warn anyone with, so the privacy policy states this limit
RETAIN_UNOPENED = timedelta(days=365)


def request_deletion(user_id: str, now: datetime | None = None) -> None:
    now = now or utcnow()
    with shared_session_scope() as db:
        user = db.get(User, user_id)
        if user is None:
            return
        if user.deleted_at is None:
            user.deleted_at = now
    end_all_sessions(user_id)
    logger.info("Deleting user %s", user_id[:8])
    pool("background").submit(_finish_quietly, user_id)


def _finish_quietly(user_id: str) -> None:
    try:
        finish_deletion(user_id)
    except Exception:
        logger.exception("Deleting user %s failed; the daily cleanup will retry", user_id[:8])


def finish_deletion(user_id: str, wait: timedelta = WAIT_FOR_SYNC) -> bool:
    # Steps 3-6. -> True once the user is completely gone; False if a sync is still
    # running after `wait` (nothing deleted yet - the daily cleanup retries).
    deadline = time.monotonic() + wait.total_seconds()
    while sync_in_progress(user_id) or is_in_flight(user_id):
        if time.monotonic() > deadline:
            logger.warning("User %s still syncing; deletion left for the daily cleanup",
                           user_id[:8])
            return False
        time.sleep(POLL)

    # ensure_ready's lock: nothing is migrating or writing the catalog into the file
    with lock_for(user_id):
        forget_database(user_id)
        forget_ready(user_id)
        path = user_database_path(user_id)
        snapshots = list(path.parent.glob(f"{user_id}.pre-*.sqlite"))
        for file in [path, path.with_name(path.name + "-wal"),
                     path.with_name(path.name + "-shm"), *snapshots]:
            # Raises if a file can't go (e.g. still open on Windows): the row stays, so
            # the daily cleanup tries again
            file.unlink(missing_ok=True)

    # Their R2 backups aren't deleted here: they expire within 30 days (deploy/README.md)

    with shared_session_scope() as db:
        user = db.get(User, user_id)
        if user is not None:
            db.delete(user)
    logger.info("User %s deleted", user_id[:8])
    return True


def daily_cleanup(now: datetime | None = None) -> list[str]:
    # -> users deleted. Unfinished deletions, then accounts unopened for a year.
    now = now or utcnow()
    with shared_session_scope() as db:
        stale = [
            user.id for user in db.query(User).filter(
                (User.deleted_at.is_not(None)) | (User.last_seen_at < now - RETAIN_UNOPENED)
            )
        ]
    done = []
    for user_id in stale:
        with shared_session_scope() as db:
            user = db.get(User, user_id)
            if user is not None and user.deleted_at is None:
                user.deleted_at = now
        end_all_sessions(user_id)
        try:
            if finish_deletion(user_id, wait=timedelta(0)):
                done.append(user_id)
        except OSError:
            logger.exception("Couldn't delete user %s's files; retrying tomorrow", user_id[:8])
    return done
