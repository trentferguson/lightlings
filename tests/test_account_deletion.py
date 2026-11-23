import threading
import time
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from lightlings.core import account_deletion, signin
from lightlings.core import sync as sync_module
from lightlings.core.db import ManualCheck, session_scope, user_context, utcnow
from lightlings.core.db.shared import User, shared_session_scope
from lightlings.core.db.users import new_user_id, open_user_database, user_database_path
from lightlings.core.matcher import set_manual_check
from lightlings.core.ready import ensure_ready
from lightlings.web.app import create_app

from .test_signin import FakeBungie, _sign_in


@pytest.fixture
def bungie(hosted, monkeypatch):
    fake = FakeBungie()
    monkeypatch.setattr(signin, "get_bungie_client", lambda: fake)
    return fake


@pytest.fixture
def client(bungie):
    with TestClient(create_app(), follow_redirects=False) as client:
        yield client


def _user(bungie_id):
    with shared_session_scope() as db:
        return db.query(User).filter_by(bungie_membership_id=bungie_id).one_or_none()


def _wait_until_gone(bungie_id):
    for _ in range(100):
        if _user(bungie_id) is None:
            return
        time.sleep(0.05)
    raise AssertionError("deletion never finished")


def _user_with_file(member_id, **fields):
    user_id = new_user_id()
    with shared_session_scope() as db:
        db.add(User(id=user_id, bungie_membership_id=member_id, **fields))
    open_user_database(user_id)
    ensure_ready(user_id)
    path = user_database_path(user_id)
    # What SQLite and the migration runner leave beside it
    for extra in ("-wal", "-shm"):
        path.with_name(path.name + extra).touch()
    path.with_name(f"{user_id}.pre-0007.sqlite").touch()
    return user_id, path


def _leftovers(user_id, path):
    return sorted(p.name for p in path.parent.iterdir() if p.name.startswith(user_id))


def test_deleting_your_account(client, bungie):
    bungie.add("alice-code", bungie_id=11, destiny_id=111, name="Alice#0001")
    token = _sign_in(client, "alice-code")
    other = _sign_in(client, "alice-code")  # a second phone
    alice = _user(11).id
    with user_context(alice):
        set_manual_check("pit-of-heresy:clear", True)
    path = user_database_path(alice)

    bearer = {"Authorization": f"Bearer {token}"}
    assert client.delete("/auth/account").status_code == 401
    assert client.delete("/auth/account", headers=bearer).status_code == 204
    # Signed out everywhere at once, before the files are even gone
    assert client.get("/api/summary", headers=bearer).status_code == 401
    assert client.get("/api/summary",
                      headers={"Authorization": f"Bearer {other}"}).status_code == 401

    _wait_until_gone(11)
    assert _leftovers(alice, path) == []

    # Signing in again is a brand-new account: nothing comes back
    fresh = _sign_in(client, "alice-code")
    assert _user(11).id != alice
    with user_context(_user(11).id), session_scope() as db:
        assert db.query(ManualCheck).count() == 0
    assert client.get("/api/summary",
                      headers={"Authorization": f"Bearer {fresh}"}).status_code == 200


def test_deletion_waits_for_a_running_sync(client):
    user_id, path = _user_with_file(21)
    with sync_module._active_guard:
        sync_module._active[user_id] = 1  # a sync is mid-run
    try:
        # Out of patience: nothing is deleted, the daily cleanup will retry
        assert not account_deletion.finish_deletion(user_id, wait=timedelta(0))
        assert path.exists() and _user(21) is not None

        finished = []
        worker = threading.Thread(
            target=lambda: finished.append(account_deletion.finish_deletion(user_id)))
        worker.start()
        time.sleep(0.3)
        assert path.exists()  # still waiting for the sync
    finally:
        sync_module._release(user_id)
    worker.join(5)
    assert finished == [True]
    assert _leftovers(user_id, path) == [] and _user(21) is None


def test_the_daily_cleanup(client):
    now = utcnow()
    unopened, unopened_path = _user_with_file(31, last_seen_at=now - timedelta(days=400))
    recent, recent_path = _user_with_file(32, last_seen_at=now - timedelta(days=100))
    stuck, stuck_path = _user_with_file(33, deleted_at=now - timedelta(days=1))

    assert sorted(account_deletion.daily_cleanup(now=now)) == sorted([unopened, stuck])
    assert _leftovers(unopened, unopened_path) == [] and _user(31) is None
    assert _leftovers(stuck, stuck_path) == [] and _user(33) is None
    assert recent_path.exists() and _user(32) is not None
