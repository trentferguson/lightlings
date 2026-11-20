from __future__ import annotations

import logging
import threading
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_

from .bond import bond_run_filter
from .bungie_auth import get_bungie_client
from .db import ActivityRun, Character, Goal, RecordState, SyncRun, session_scope, utcnow
from .db.account import get_account, mark_synced
from .demo import is_demo_account
from .integrations.bungie_client import (
    COMPONENT_CHARACTERS,
    COMPONENT_PROFILES,
    COMPONENT_RECORDS,
    BungieAPIError,
    BungieAuthError,
    BungieClient,
)
from .matcher import run_matcher

logger = logging.getLogger(__name__)

# DestinyRecordState flag: set while the record's objectives are incomplete
RECORD_OBJECTIVE_NOT_COMPLETED = 4

# Profile-scoped records are stored under this character id
PROFILE_SCOPE = 0

# Only one sync at a time
_sync_lock = threading.Lock()

# A "running" sync row older than this is assumed to be from a crashed process
STALE_RUN_AFTER = timedelta(minutes=10)

# PGCRs are one Bungie request each, so cap how many one sync fetches
MAX_PGCRS_PER_SYNC = 100

# Sync log rows kept (the app shows the latest few); older ones are pruned
KEEP_SYNC_RUNS = 200


class SyncInProgressError(RuntimeError):
    pass


class SyncDisabledError(RuntimeError):
    # The demo account has nothing on Bungie's side to sync
    pass


@dataclass
class SyncResult:
    run_id: int
    first_sync: bool
    status: str = "running"
    characters: int = 0
    records_seen: int = 0
    records_newly_completed: int = 0
    activities_added: int = 0
    pgcrs_fetched: int = 0
    newly_completed: list[str] = field(default_factory=list)
    # Non-fatal problems (one character's history, one PGCR) - the rest still syncs
    errors: list[str] = field(default_factory=list)


def run_sync(client: BungieClient | None = None) -> SyncResult:
    if not _sync_lock.acquire(blocking=False):
        raise SyncInProgressError("A sync is already running")
    try:
        return _run_sync(client or get_bungie_client())
    finally:
        _sync_lock.release()


def _run_sync(client: BungieClient | None) -> SyncResult:
    if client is None:
        raise BungieAuthError(
            "Bungie API not configured (LL_BUNGIE_API_KEY / LL_BUNGIE_CLIENT_ID)"
        )
    account = get_account()
    if account is None:
        raise BungieAuthError("No Bungie account linked. Run: python -m lightlings auth")
    if is_demo_account(account):
        raise SyncDisabledError(
            "Demo account - sync disabled (use the simulate command to add runs)"
        )

    first_sync = account.last_synced_at is None
    result = SyncResult(run_id=_start_run(first_sync), first_sync=first_sync)
    mtype, mid = account.membership_type, account.destiny_membership_id
    logger.info("Sync %d started (first sync: %s)", result.run_id, result.first_sync)

    try:
        profile = client.get_profile(
            mtype, mid, [COMPONENT_PROFILES, COMPONENT_CHARACTERS, COMPONENT_RECORDS]
        )
        character_ids = _sync_characters(client, mtype, mid, profile, result)
        _sync_records(profile, result)

        # Records are the baseline: once they're in, the account counts as synced, even if
        # some history below fails and gets retried next time
        mark_synced()

        for character_id in character_ids:
            try:
                result.activities_added += _sync_history(client, mtype, mid, character_id)
            except BungieAuthError:
                raise
            except BungieAPIError as exc:
                logger.warning("History sync failed for character %s: %s", character_id, exc)
                result.errors.append(f"history {character_id}: {exc}")

        _fetch_pgcrs(client, result)

        result.newly_completed = run_matcher().added
    except Exception as exc:
        result.status = "error"
        _finish_run(result, error_message=str(exc))
        raise

    result.status = "partial" if result.errors else "success"
    _finish_run(result, error_message="; ".join(result.errors) or None)
    logger.info(
        "Sync %d %s: %d records newly completed, %d activities added, %d PGCRs fetched",
        result.run_id, result.status, result.records_newly_completed,
        result.activities_added, result.pgcrs_fetched,
    )
    return result


def _start_run(first_sync: bool) -> int:
    with session_scope() as db:
        # The thread lock only covers this process, and the CLI and the server's scheduler
        # are separate ones, so also refuse if the DB shows a recent run in progress. Older
        # "running" rows are crashed runs.
        cutoff = utcnow() - STALE_RUN_AFTER
        active = (
            db.query(SyncRun)
            .filter(SyncRun.status == "running", SyncRun.started_at > cutoff)
            .first()
        )
        if active is not None:
            raise SyncInProgressError(f"Sync {active.id} is already running")

        run = SyncRun(first_sync=first_sync)
        db.add(run)
        db.flush()
        return run.id


def _finish_run(result: SyncResult, error_message: str | None) -> None:
    with session_scope() as db:
        run = db.get(SyncRun, result.run_id)
        run.finished_at = utcnow()
        run.status = result.status
        run.error_message = error_message
        run.records_newly_completed = result.records_newly_completed
        run.activities_added = result.activities_added
        run.pgcrs_fetched = result.pgcrs_fetched

        cutoff = (
            db.query(SyncRun.id).order_by(SyncRun.id.desc()).offset(KEEP_SYNC_RUNS).limit(1).scalar()
        )
        if cutoff is not None:
            db.query(SyncRun).filter(SyncRun.id <= cutoff).delete(synchronize_session=False)


def _sync_characters(
    client: BungieClient, mtype: int, mid: int, profile: dict[str, Any], result: SyncResult
) -> list[int]:
    live = {int(cid): c for cid, c in (profile.get("characters", {}).get("data") or {}).items()}

    # Account stats also list deleted characters, whose history still counts
    deleted: set[int] = set()
    try:
        stats = client.get_account_stats(mtype, mid) or {}
        deleted = {int(c["characterId"]) for c in stats.get("characters", []) if c.get("deleted")}
    except BungieAPIError as exc:
        logger.warning("Couldn't list deleted characters: %s", exc)
        result.errors.append(f"deleted characters: {exc}")

    with session_scope() as db:
        for character_id in live.keys() | deleted:
            row = db.get(Character, character_id) or Character(character_id=character_id)
            data = live.get(character_id)
            row.deleted = data is None
            if data is not None:
                row.class_type = data.get("classType")
                row.light = data.get("light")
                row.date_last_played = _parse_time(data.get("dateLastPlayed"))
            db.add(row)
        # No autoflush, so flush or the query below won't see the new rows
        db.flush()

        # Deleted characters never get new history - skip them once fully backfilled
        to_sync = [
            c.character_id
            for c in db.query(Character).all()
            if not (c.deleted and c.history_backfilled)
        ]

    result.characters = len(live) + len(deleted)
    return to_sync


def _sync_records(profile: dict[str, Any], result: SyncResult) -> None:
    incoming: dict[tuple[int, int], int] = {}
    profile_records = (profile.get("profileRecords") or {}).get("data") or {}
    for record_hash, record in (profile_records.get("records") or {}).items():
        incoming[(int(record_hash), PROFILE_SCOPE)] = record["state"]

    character_records = (profile.get("characterRecords") or {}).get("data") or {}
    for character_id, data in character_records.items():
        for record_hash, record in (data.get("records") or {}).items():
            incoming[(int(record_hash), int(character_id))] = record["state"]

    now = utcnow()
    with session_scope() as db:
        # One query for all existing rows instead of ~6k individual lookups
        existing = {(r.record_hash, r.character_id): r for r in db.query(RecordState).all()}

        for key, state in incoming.items():
            completed = not state & RECORD_OBJECTIVE_NOT_COMPLETED
            row = existing.get(key)

            if row is None:
                row = RecordState(record_hash=key[0], character_id=key[1], completed=False)
                db.add(row)

            if completed and not row.completed:
                if result.first_sync:
                    row.completed_before_tracking = True
                else:
                    row.first_completed_at = now
                    result.records_newly_completed += 1

            row.state = state
            row.completed = completed
            row.updated_at = now

    result.records_seen = len(incoming)


def _sync_history(client: BungieClient, mtype: int, mid: int, character_id: int) -> int:
    with session_scope() as db:
        backfilled = db.get(Character, character_id).history_backfilled

    added = 0
    page = 0
    reached_end = False

    while True:
        activities = client.get_activity_history(mtype, mid, character_id, page=page)
        if not activities:
            reached_end = True
            break

        runs = [_to_run(a, character_id) for a in activities]
        with session_scope() as db:
            known = {
                instance_id
                for (instance_id,) in db.query(ActivityRun.instance_id).filter(
                    ActivityRun.character_id == character_id,
                    ActivityRun.instance_id.in_([r.instance_id for r in runs]),
                )
            }
            new_runs = [r for r in runs if r.instance_id not in known]
            db.add_all(new_runs)
        added += len(new_runs)

        if new_runs:
            logger.info("Character %s history page %d: %d new", character_id, page, len(new_runs))
        else:
            logger.debug("Character %s history page %d: nothing new", character_id, page)

        # Caught up with runs we already have. Before the first full backfill finishes, keep
        # going instead - an interrupted sync may have left a gap.
        if backfilled and known:
            break
        page += 1

    with session_scope() as db:
        character = db.get(Character, character_id)
        character.last_history_sync_at = utcnow()
        if reached_end:
            character.history_backfilled = True

    return added


def _to_run(activity: dict[str, Any], character_id: int) -> ActivityRun:
    details = activity["activityDetails"]
    values = activity.get("values") or {}

    def value(name: str) -> float | None:
        return ((values.get(name) or {}).get("basic") or {}).get("value")

    def as_int(name: str) -> int | None:
        raw = value(name)
        return int(raw) if raw is not None else None

    return ActivityRun(
        instance_id=int(details["instanceId"]),
        character_id=character_id,
        activity_hash=details["referenceId"],
        director_activity_hash=details.get("directorActivityHash"),
        mode=details.get("mode"),
        period=_parse_time(activity["period"]),
        completed=value("completed") == 1,
        completion_reason=as_int("completionReason"),
        deaths=as_int("deaths") or 0,
        # History has this for every run - enough for the solo / joined-midway / personal-best
        # Bond bonuses without a PGCR
        player_count=as_int("playerCount"),
        start_seconds=as_int("startSeconds"),
        time_played_seconds=as_int("timePlayedSeconds"),
    )


def _fetch_pgcrs(client: BungieClient, result: SyncResult) -> None:
    # PGCRs are only read for Bond (fireteam size, trait conditions), which ignores runs
    # before tracking - so a veteran's first sync makes zero PGCR calls, not thousands.
    account = get_account()
    tracking_started_at = account.tracking_started_at if account else None
    if tracking_started_at is None:
        return
    with session_scope() as db:
        # Only runs some catalog goal cares about, or that earn Bond (trait conditions read
        # the PGCR's kill stats)
        target_hashes = {
            h
            for (hashes,) in db.query(Goal.activity_hashes).filter(Goal.verify_method == "activity")
            for h in hashes or []
        }
        targets = []
        if target_hashes:
            targets.append(ActivityRun.activity_hash.in_(target_hashes))
        bond_filter = bond_run_filter(db)
        if bond_filter is not None:
            targets.append(bond_filter)
        if not targets:
            return
        # Distinct: an instance listed under two characters has one PGCR
        instance_ids = sorted({
            instance_id
            for (instance_id,) in db.query(ActivityRun.instance_id).filter(
                ActivityRun.completed.is_(True),
                or_(*targets),
                ActivityRun.pgcr_fetched_at.is_(None),
                ActivityRun.period >= tracking_started_at,
            )
        })

    # Capped so a backlog can't make one sync run long. The rest stay unfetched and the
    # next sync picks them up (oldest first).
    for instance_id in instance_ids[:MAX_PGCRS_PER_SYNC]:
        try:
            pgcr = client.get_pgcr(instance_id)
        except BungieAuthError:
            raise
        except BungieAPIError as exc:
            logger.warning("PGCR %s failed: %s", instance_id, exc)
            result.errors.append(f"pgcr {instance_id}: {exc}")
            continue

        entries = pgcr.get("entries") or []
        players = {e["player"]["destinyUserInfo"]["membershipId"] for e in entries}
        fireteam_deaths = sum(
            ((e.get("values") or {}).get("deaths") or {}).get("basic", {}).get("value", 0)
            for e in entries
        )

        with session_scope() as db:
            for run in db.query(ActivityRun).filter(ActivityRun.instance_id == instance_id):
                run.player_count = len(players)
                run.fireteam_deaths = int(fireteam_deaths)
                run.started_from_beginning = pgcr.get("activityWasStartedFromBeginning")
                run.pgcr_stats = _kill_stats(entries, run.character_id)
                run.pgcr_fetched_at = utcnow()
        result.pgcrs_fetched += 1


def _kill_stats(entries: list[dict[str, Any]], character_id: int) -> dict[str, int] | None:
    # One character's kill breakdown from a PGCR, for playstyle trait conditions. None if
    # the character isn't in it (e.g. it left before the report).
    entry = next((e for e in entries if str(e.get("characterId")) == str(character_id)), None)
    if entry is None:
        return None
    extended = (entry.get("extended") or {}).get("values") or {}

    def stat(values: dict[str, Any], name: str) -> int:
        return int(((values.get(name) or {}).get("basic") or {}).get("value") or 0)

    return {
        "kills": stat(entry.get("values") or {}, "kills"),
        "precision": stat(extended, "precisionKills"),
        "grenade": stat(extended, "weaponKillsGrenade"),
        "melee": stat(extended, "weaponKillsMelee"),
        "super": stat(extended, "weaponKillsSuper"),
        "ability": stat(extended, "weaponKillsAbility"),
    }


def _parse_time(raw: str | None) -> datetime | None:
    # Bungie timestamps are ISO 8601 UTC ("...Z") -> naive UTC
    if not raw:
        return None
    return datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(UTC).replace(tzinfo=None)
