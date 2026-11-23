import threading
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from lightlings.core import hosted_sync, signin
from lightlings.core import sync as sync_module
from lightlings.core.config import reload_config
from lightlings.core.db import SyncRun, session_scope, user_context, utcnow
from lightlings.core.db.account import save_account
from lightlings.core.db.shared import User, shared_session_scope
from lightlings.core.db.users import new_user_id, open_user_database
from lightlings.core.integrations.bungie_client import BungieAuthError
from lightlings.core.integrations.rate_limit import TokenBucket
from lightlings.core.ready import ensure_ready
from lightlings.web.app import app, create_app

from .conftest import link_account
from .test_sync import FakeBungie


def test_the_rate_limit_is_shared_and_background_yields():
    now = [0.0]
    slept = []

    def sleep(seconds):
        slept.append(round(seconds, 3))
        now[0] += seconds

    bucket = TokenBucket(rate=10, clock=lambda: now[0], sleep=sleep)
    for _ in range(10):
        assert bucket.take() == 0  # a full bucket: a burst goes straight out
    assert bucket.take() == pytest.approx(0.1)  # then 10 a second

    now[0] += 0.5  # half refilled (5 tokens)
    # Background may only spend the top half, so it waits; a player's sync doesn't
    assert bucket.take(background=True) == pytest.approx(0.1)
    assert bucket.take() == 0


class SlowBungie(FakeBungie):
    # Holds the sync open until the test lets it finish
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.release = threading.Event()

    def get_profile(self, *args):
        assert self.release.wait(10)
        return super().get_profile(*args)


class ExpiredBungie(FakeBungie):
    def get_profile(self, *args):
        raise BungieAuthError("Bungie auth error: token revoked")


def _poll(client, run_id):
    for _ in range(200):
        run = client.get(f"/api/sync/runs/{run_id}").json()
        if run["status"] != "running":
            return run
        time.sleep(0.05)
    raise AssertionError("sync never finished")


def test_sync_now_answers_at_once_and_is_polled(monkeypatch):
    fake = SlowBungie()
    monkeypatch.setattr(sync_module, "get_bungie_client", lambda: fake)
    with TestClient(app) as client:
        link_account()
        started = client.post("/api/sync")
        assert started.status_code == 202
        body = started.json()
        assert body["started"] and body["run"]["status"] == "running"
        run_id = body["run"]["id"]

        # Tapping again (or the scheduler getting there first) joins the running sync
        again = client.post("/api/sync")
        assert again.status_code == 200
        assert again.json() == {"started": False, "run": again.json()["run"]}
        assert again.json()["run"]["id"] == run_id

        fake.release.set()
        run = _poll(client, run_id)
        assert run["status"] == "success" and run["error_code"] is None

        # A minute's grace: a sync that just finished is returned, Bungie isn't called
        recent = client.post("/api/sync")
        assert recent.status_code == 200
        assert recent.json()["run"]["id"] == run_id
        assert client.get("/api/sync/runs/9999").status_code == 404


def test_a_failed_sync_tells_the_app_why(monkeypatch):
    monkeypatch.setattr(sync_module, "get_bungie_client", lambda: ExpiredBungie())
    with TestClient(app) as client:
        link_account()
        run_id = client.post("/api/sync").json()["run"]["id"]
        run = _poll(client, run_id)
        assert (run["status"], run["error_code"]) == ("error", "bungie_reauth_required")
        # Errors don't get the minute's grace: trying again starts a new sync
        assert client.post("/api/sync").json()["run"]["id"] != run_id


def _hosted_user(member_id, seen_ago=timedelta(0), next_sync_in=None, **fields):
    now = utcnow()
    user_id = new_user_id()
    with shared_session_scope() as db:
        db.add(User(id=user_id, bungie_membership_id=member_id, last_seen_at=now - seen_ago,
                    next_sync_at=None if next_sync_in is None else now + next_sync_in,
                    **fields))
    return user_id


@pytest.fixture(autouse=True)
def nothing_in_flight():
    # tick(run=...) stands in for the pool, so nothing ever finishes and clears these
    hosted_sync._in_flight.clear()
    yield
    hosted_sync._in_flight.clear()


@pytest.fixture
def hosted_app(hosted, monkeypatch):
    with TestClient(create_app()) as client:  # opens shared.sqlite; no scheduler (interval 0)
        monkeypatch.setenv("LL_SYNC_INTERVAL_MINUTES", "15")
        reload_config()
        yield client


def test_who_the_background_sync_visits(hosted_app):
    now = utcnow()
    new = _hosted_user(1)
    today = _hosted_user(2, seen_ago=timedelta(hours=2), next_sync_in=-timedelta(minutes=1))
    this_week = _hosted_user(3, seen_ago=timedelta(days=3), next_sync_in=-timedelta(hours=2))
    this_month = _hosted_user(4, seen_ago=timedelta(days=10), next_sync_in=-timedelta(hours=1))
    _hosted_user(5, seen_ago=timedelta(days=40))                  # paused
    _hosted_user(6, next_sync_in=timedelta(minutes=5))           # not due yet
    _hosted_user(7, reauth_required_at=now)                      # needs to sign in again
    _hosted_user(8, deleted_at=now)                              # being deleted

    visited = []
    picked = hosted_sync.tick(now=now, run=visited.append)
    # Never-synced first, then whoever has waited longest; at most one per worker
    assert picked == visited == [new, this_week, this_month, today]

    with shared_session_scope() as db:
        booked = {u.id: u.next_sync_at - now for u in db.query(User) if u.id in picked}
    assert booked[new] == booked[today] == timedelta(minutes=15)
    assert booked[this_week] == timedelta(hours=1)
    assert booked[this_month] == timedelta(days=1)
    # Booked before running, so the next tick doesn't hand them out again
    hosted_sync._in_flight.clear()
    assert hosted_sync.tick(now=now, run=visited.append) == []


def test_a_full_pool_takes_no_more(hosted_app):
    for member_id in range(10):
        _hosted_user(100 + member_id)
    assert len(hosted_sync.tick(run=lambda _: None)) == hosted_sync.WORKERS
    # Still "in flight" (run never finished them): nothing more until they do
    assert hosted_sync.tick(run=lambda _: None) == []


def test_a_dead_bungie_login_stops_background_syncs(hosted_app, monkeypatch):
    user_id = _hosted_user(1)
    open_user_database(user_id)
    ensure_ready(user_id)
    with user_context(user_id):
        save_account(bungie_membership_id=1, membership_type=3, destiny_membership_id=11,
                     display_name="Alice#0001", access_token="t",
                     access_expires_at=utcnow() + timedelta(hours=1),
                     refresh_token=None, refresh_expires_at=None)

    monkeypatch.setattr(hosted_sync, "get_bungie_client", lambda background: FakeBungie())
    hosted_sync.sync_user(user_id)
    with user_context(user_id), session_scope() as db:
        assert db.query(SyncRun).one().status == "success"

    monkeypatch.setattr(hosted_sync, "get_bungie_client", lambda background: ExpiredBungie())
    hosted_sync.sync_user(user_id)
    with shared_session_scope() as db:
        assert db.get(User, user_id).reauth_required_at is not None
    assert user_id not in hosted_sync.tick(run=lambda _: None)

    # Signing in again brings them back, due right away
    signin._find_or_create_user(1, "Alice#0001", utcnow())
    with shared_session_scope() as db:
        user = db.get(User, user_id)
        assert user.reauth_required_at is None and user.next_sync_at is None
    assert hosted_sync.tick(run=lambda _: None) == [user_id]
