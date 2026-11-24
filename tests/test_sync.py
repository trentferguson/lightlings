from datetime import datetime, timedelta

import pytest

from lightlings.core import scheduler
from lightlings.core import sync as sync_module
from lightlings.core.bond import load_bond_rules
from lightlings.core.catalog import load_catalog
from lightlings.core.config import AppConfig, BungieSettings
from lightlings.core.db import (
    ActivityRun,
    BungieAccount,
    Character,
    RecordState,
    SyncRun,
    session_scope,
    utcnow,
)
from lightlings.core.db.account import get_account, save_account
from lightlings.core.integrations.bungie_client import BungieAPIError
from lightlings.core.sync import SyncInProgressError, run_sync

from .conftest import REPO_CONTENT_DIR

SHATTERED_THRONE = 2032534090  # catalog activity hash (clear has no triumph)
PATROL = 999
PATROL_MODE = 6
DUNGEON_MODE = 82

LIVE_CHAR = 111
DELETED_CHAR = 222

DONE = 0
NOT_DONE = 4

# A run after tracking started (the first sync) - only those get PGCRs
LATER = (utcnow() + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")


def activity(instance_id, ref=PATROL, completed=True, deaths=0, period="2020-01-01T00:00:00Z",
             mode=PATROL_MODE):
    return {
        "period": period,
        "activityDetails": {"instanceId": str(instance_id), "referenceId": ref, "mode": mode},
        "values": {
            "completed": {"basic": {"value": 1.0 if completed else 0.0}},
            "completionReason": {"basic": {"value": 0.0 if completed else 2.0}},
            "deaths": {"basic": {"value": float(deaths)}},
        },
    }


class FakeBungie:
    def __init__(self, records=None, character_records=None, history=None):
        self.records = records or {}
        self.character_records = character_records or {}
        self.history = history or {}  # {character_id: [page0, page1, ...]}
        self.history_calls = []
        self.pgcr_calls = []
        self.fail_history_for = set()

    def get_profile(self, mtype, mid, components):
        return {
            "characters": {"data": {str(LIVE_CHAR): {"classType": 1, "light": 300,
                                                       "dateLastPlayed": "2026-11-01T00:00:00Z"}}},
            "profileRecords": {"data": {"records": {
                str(h): {"state": s} for h, s in self.records.items()}}},
            "characterRecords": {"data": {
                str(cid): {"records": {str(h): {"state": s} for h, s in recs.items()}}
                for cid, recs in self.character_records.items()}},
        }

    def get_account_stats(self, mtype, mid):
        return {"characters": [
            {"characterId": str(LIVE_CHAR), "deleted": False},
            {"characterId": str(DELETED_CHAR), "deleted": True},
        ]}

    def get_activity_history(self, mtype, mid, character_id, page=0):
        self.history_calls.append((character_id, page))
        if character_id in self.fail_history_for:
            raise BungieAPIError("boom")
        pages = self.history.get(character_id, [])
        return pages[page] if page < len(pages) else []

    def get_pgcr(self, instance_id):
        self.pgcr_calls.append(instance_id)

        def stat(value):
            return {"basic": {"value": float(value)}}

        return {
            "activityWasStartedFromBeginning": True,
            "entries": [{
                "player": {"destinyUserInfo": {"membershipId": "1"}},
                "characterId": str(LIVE_CHAR),
                "values": {"deaths": stat(0), "kills": stat(50)},
                "extended": {"values": {
                    "precisionKills": stat(20), "weaponKillsGrenade": stat(3),
                    "weaponKillsMelee": stat(5), "weaponKillsSuper": stat(2),
                }},
            }],
        }


def link(destiny_membership_id=500, access_in=3600, token="t"):
    return save_account(
        bungie_membership_id=1, membership_type=3, destiny_membership_id=destiny_membership_id,
        display_name="Tester#0001", access_token=token,
        access_expires_at=utcnow() + timedelta(seconds=access_in),
        refresh_token=None, refresh_expires_at=None,
    )


@pytest.fixture(autouse=True)
def linked_account():
    load_catalog(REPO_CONTENT_DIR)
    load_bond_rules(REPO_CONTENT_DIR / "bond" / "bond.yaml")  # PGCR targeting reads them
    link()


def record(record_hash, character_id=0):
    with session_scope() as db:
        return db.get(RecordState, (record_hash, character_id))


def stored_run(instance_id, character_id=LIVE_CHAR):
    with session_scope() as db:
        return db.get(ActivityRun, (instance_id, character_id))


def test_first_sync_marks_records_before_tracking_and_later_ones_get_dated():
    fake = FakeBungie(records={1: DONE, 2: NOT_DONE}, character_records={LIVE_CHAR: {3: DONE}})
    result = run_sync(fake)
    assert (result.first_sync, result.records_seen, result.records_newly_completed) == (
        True, 3, 0)
    assert record(1).completed_before_tracking and record(1).first_completed_at is None
    assert not record(2).completed
    assert record(3, LIVE_CHAR).completed_before_tracking  # character-scoped
    assert get_account().last_synced_at is not None

    fake.records[2] = DONE
    result = run_sync(fake)
    assert (result.first_sync, result.records_newly_completed) == (False, 1)
    assert record(2).first_completed_at is not None and not record(2).completed_before_tracking
    assert record(1).completed_before_tracking  # untouched


def test_history_includes_deleted_characters_and_stops_at_known_runs():
    fake = FakeBungie(history={LIVE_CHAR: [[activity(11)], [activity(10)]],
                               DELETED_CHAR: [[activity(20)]]})
    result = run_sync(fake)
    assert (result.characters, result.activities_added) == (2, 3)
    with session_scope() as db:
        assert db.get(Character, DELETED_CHAR).deleted
        assert db.get(Character, LIVE_CHAR).history_backfilled

    fake.history[LIVE_CHAR] = [[activity(12), activity(11)], [activity(10)]]
    fake.history_calls.clear()
    assert run_sync(fake).activities_added == 1
    # Stopped on page 0 after a known run; the deleted character is skipped once backfilled
    assert fake.history_calls == [(LIVE_CHAR, 0)]


def test_an_interrupted_backfill_keeps_paging_past_known_runs():
    fake = FakeBungie(history={LIVE_CHAR: [[activity(11)], [activity(10)]]})
    fake.fail_history_for = {LIVE_CHAR}
    assert run_sync(fake).status == "partial"

    fake.fail_history_for = set()
    with session_scope() as db:  # as if page 0 was stored before the failure
        db.add(ActivityRun(instance_id=11, character_id=LIVE_CHAR, activity_hash=PATROL,
                           period=utcnow(), completed=True))
    assert run_sync(fake).activities_added == 1  # run 10 on page 1 was still reached
    with session_scope() as db:
        assert db.get(Character, LIVE_CHAR).history_backfilled


def test_pgcrs_are_fetched_only_for_runs_that_need_one(monkeypatch):
    monkeypatch.setattr(sync_module, "MAX_PGCRS_PER_SYNC", 1)
    fake = FakeBungie(history={LIVE_CHAR: [[
        activity(30, ref=SHATTERED_THRONE, period=LATER),
        activity(31, ref=SHATTERED_THRONE, completed=False, period=LATER),
        activity(32, ref=PATROL, period=LATER),
        # Dungeon runs earn Bond (and feed playstyle traits) even outside the catalog
        activity(60, ref=12345, mode=DUNGEON_MODE, period=LATER),
        # Bond ignores runs from before tracking, so they never need one
        activity(33, ref=SHATTERED_THRONE),
    ]]})
    assert run_sync(fake).pgcrs_fetched == 1
    assert fake.pgcr_calls == [30]  # capped per sync...
    run = stored_run(30)
    assert (run.player_count, run.fireteam_deaths, run.started_from_beginning) == (1, 0, True)
    assert run.pgcr_stats == {"kills": 50, "precision": 20, "grenade": 3, "melee": 5,
                              "super": 2, "ability": 0}
    run_sync(fake)
    assert fake.pgcr_calls == [30, 60]  # ...the rest come next time
    run_sync(fake)
    assert fake.pgcr_calls == [30, 60]  # and nothing is fetched twice


def test_one_instance_on_two_characters_keeps_both_rows_and_one_pgcr():
    # Seen on a real account: one Pit of Heresy instance listed under two characters
    fake = FakeBungie(history={
        LIVE_CHAR: [[activity(40, ref=SHATTERED_THRONE, completed=False, period=LATER),
                     activity(70, ref=SHATTERED_THRONE, period=LATER)]],
        DELETED_CHAR: [[activity(40, ref=SHATTERED_THRONE, period=LATER),
                        activity(70, ref=SHATTERED_THRONE, period=LATER)]],
    })
    assert run_sync(fake).activities_added == 4
    assert fake.pgcr_calls == [40, 70]
    assert not stored_run(40).completed
    deleted_copy = stored_run(40, DELETED_CHAR)
    assert deleted_copy.completed and deleted_copy.player_count == 1
    # Kill stats are per character: the deleted one isn't in the PGCR's entries
    assert stored_run(70).pgcr_stats["precision"] == 20
    assert stored_run(70, DELETED_CHAR).pgcr_stats is None


def test_sync_runs_are_logged_locked_and_pruned(monkeypatch):
    run_sync(FakeBungie())
    with session_scope() as db:
        run = db.query(SyncRun).one()
        assert (run.status, run.first_sync) == ("success", True) and run.finished_at is not None
        # A recent "running" row means a sync in another process (CLI vs server)
        db.add(SyncRun(status="running", started_at=utcnow()))
    with pytest.raises(SyncInProgressError):
        run_sync(FakeBungie())
    # ...but one from a crashed sync doesn't block forever
    with session_scope() as db:
        db.query(SyncRun).filter(SyncRun.status == "running").one().started_at -= timedelta(hours=1)
    assert run_sync(FakeBungie()).status == "success"

    monkeypatch.setattr(sync_module, "KEEP_SYNC_RUNS", 3)
    for _ in range(3):
        run_sync(FakeBungie())
    with session_scope() as db:
        ids = [r.id for r in db.query(SyncRun).order_by(SyncRun.id)]
    assert len(ids) == 3 and ids == list(range(ids[0], ids[0] + 3))  # the newest three


def test_linking_a_different_account_wipes_the_old_ones_data():
    run_sync(FakeBungie(records={1: DONE}, history={LIVE_CHAR: [[activity(10)]]}))
    assert not link(token="t-new")  # the same account again keeps everything
    assert get_account().last_synced_at is not None and record(1) is not None

    assert link(destiny_membership_id=600)
    assert get_account().last_synced_at is None
    with session_scope() as db:
        assert db.query(RecordState).count() == 0
        assert db.query(ActivityRun).count() == 0
        assert db.query(Character).count() == 0


class _Result:
    newly_completed: list[str] = []


def test_scheduled_sync_skips_until_it_can_run(monkeypatch):
    calls = []
    monkeypatch.setattr(scheduler, "run_sync", lambda: calls.append("sync") or _Result())
    monkeypatch.setattr(scheduler, "get_bungie_client", lambda: object())
    monkeypatch.setattr(scheduler, "_last_skip_reason", None)
    with session_scope() as db:
        db.query(BungieAccount).delete()

    scheduler._run_scheduled_sync()  # no account linked
    link(access_in=-60)              # expired, no refresh token
    scheduler._run_scheduled_sync()
    assert calls == []
    link()
    scheduler._run_scheduled_sync()
    assert calls == ["sync"]

    # Expected failures must not raise - the scheduler thread would log a crash
    for exc in (SyncInProgressError("busy"), BungieAPIError("maintenance")):
        def boom(exc=exc):
            raise exc
        monkeypatch.setattr(scheduler, "run_sync", boom)
        scheduler._run_scheduled_sync()


def test_scheduler_starts_soon_and_stops():
    assert scheduler.start_sync_scheduler(AppConfig(sync_interval_minutes=0)) is None
    assert scheduler.next_sync_at() is None
    configured = AppConfig(bungie=BungieSettings(api_key="k", client_id="1"),
                           sync_interval_minutes=15)
    try:
        assert scheduler.start_sync_scheduler(configured) is not None
        next_run = scheduler.next_sync_at()
        # First run shortly after startup, not a full interval later
        assert next_run - datetime.now(next_run.tzinfo) < timedelta(minutes=1)
    finally:
        scheduler.stop_sync_scheduler()
    assert scheduler.next_sync_at() is None


def test_progress_is_reported_after_every_history_page():
    # The app's first-sync counter reads the run row, so it must move mid-character
    seen = []

    class Watching(FakeBungie):
        def get_activity_history(self, mtype, mid, character_id, page=0):
            if character_id == LIVE_CHAR:
                with session_scope() as db:
                    seen.append(db.query(SyncRun).one().activities_added)
            return super().get_activity_history(mtype, mid, character_id, page)

    fake = Watching(history={LIVE_CHAR: [[activity(1), activity(2)], [activity(3)]]})
    assert run_sync(fake).activities_added == 3
    assert seen == [0, 2, 3]


def test_a_failed_sync_leaves_a_problem_for_home_until_one_works():
    from lightlings.core.sync import sync_problem

    class Down(FakeBungie):
        def __init__(self, status):
            super().__init__()
            self.status = status

        def get_profile(self, mtype, mid, components):
            raise BungieAPIError("Bungie is down", self.status)

    for status, problem in (("SystemDisabled", "maintenance"), (None, "bungie")):
        try:
            run_sync(Down(status))
        except BungieAPIError:
            pass
        with session_scope() as db:
            assert sync_problem(db) == problem

    run_sync(FakeBungie())
    with session_scope() as db:
        assert sync_problem(db) is None
