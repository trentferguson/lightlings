from datetime import timedelta

import pytest

from lightlings.core.db import ActivityRun, session_scope, utcnow
from lightlings.core.demo import (
    DEMO_MEMBERSHIP_ID,
    DemoError,
    is_demo_database,
    seed_demo,
    simulate_run,
)
from lightlings.core.sync import SyncDisabledError, run_sync

from .conftest import link_account, load_shipped_content


@pytest.fixture(autouse=True)
def content():
    load_shipped_content(unlock_all=False)


def test_demo_mode_stays_away_from_real_data():
    # The test DB is test.sqlite - exactly the "real database" case
    assert not is_demo_database()
    with pytest.raises(DemoError, match="Refusing to seed"):
        seed_demo()
    link_account(membership_id=4611686018558376290)
    with pytest.raises(DemoError, match="isn't the demo account"):
        simulate_run("lost-sector")

    link_account(membership_id=DEMO_MEMBERSHIP_ID)
    with pytest.raises(SyncDisabledError):
        run_sync(client=object())


def test_simulated_runs_earn_bond_and_complete_goals():
    link_account(tracking_started_at=utcnow() - timedelta(days=7), membership_id=DEMO_MEMBERSHIP_ID)
    result = simulate_run("lost-sector-master", content_id="ls-perdition")
    assert result["activity"] == "Perdition"
    award = result["bond_award"]
    assert award.companion_id == "chicken"
    # solo x deathless x first this week, plus the Chicken's deathless trait
    assert award.xp == round(30 * 1.5 * 1.25 * 1.25 * 1.2)
    assert award.tags[-1] == "perk"
    # Master implies Expert, both newly completed (unseen, for the app to celebrate)
    assert set(result["completions_added"]) == {"ls-perdition:master", "ls-perdition:expert"}

    # `period` is the start, so start + time played must not be in the future - or one
    # simulated run would also fulfil the wish made right after it
    simulate_run("lost-sector", time_played=900)
    with session_scope() as db:
        run = db.query(ActivityRun).filter(ActivityRun.time_played_seconds == 900).one()
        assert run.period + timedelta(seconds=run.time_played_seconds) <= utcnow()

    assert simulate_run("crucible")["bond_award"] is None  # untracked: earns nothing


def test_syncing_the_demo_returns_the_last_run_instead_of_failing():
    from fastapi.testclient import TestClient

    from lightlings.core.db import SyncRun
    from lightlings.web.app import app

    link_account(membership_id=DEMO_MEMBERSHIP_ID)
    with session_scope() as db:
        db.add(SyncRun(started_at=utcnow(), finished_at=utcnow() - timedelta(hours=1),
                       status="success", first_sync=True))

    with TestClient(app) as client:
        response = client.post("/api/sync")
    assert response.status_code == 200
    assert response.json()["started"] is False
    assert response.json()["run"]["status"] == "success"


def test_demo_panel_is_hidden_on_a_real_database():
    from fastapi.testclient import TestClient

    from lightlings.web.app import app

    link_account(membership_id=DEMO_MEMBERSHIP_ID)
    with TestClient(app) as client:
        assert client.get("/demo").status_code == 404
        assert client.get("/api/demo/state").status_code == 404
        assert client.post("/api/demo/reset-board").status_code == 404


def test_demo_panel_runs_the_demo_commands(monkeypatch):
    from fastapi.testclient import TestClient

    from lightlings.web.app import app
    from lightlings.web.routers import demo as demo_router

    # The test database stands in for demo.sqlite (seeding still refuses: core checks too)
    monkeypatch.setattr(demo_router, "is_demo_database", lambda: True)
    link_account(tracking_started_at=utcnow() - timedelta(days=7), membership_id=DEMO_MEMBERSHIP_ID)
    with TestClient(app) as client:
        assert "Demo panel" in client.get("/demo").text

        state = client.get("/api/demo/state").json()
        assert state["seeded"] is True
        assert ["ls-perdition", "Perdition"] in state["activities"]["lost-sector-master"]
        assert "Duality" in [name for _, name in state["activities"]["dungeon"]]
        assert next(g for g in state["goals"] if g["id"] == "ls-perdition:master")["status"] is None

        run = client.post("/api/demo/simulate",
                          json={"kind": "lost-sector-master", "activity": "ls-perdition"}).json()
        assert run["activity"] == "Perdition" and run["bond"]["xp"] > 0
        assert "ls-perdition:master" in run["completions_added"]
        dungeon = client.post("/api/demo/simulate", json={"kind": "dungeon", "activity": "Duality"})
        assert dungeon.json()["activity"] == "Duality"
        assert client.post("/api/demo/simulate",
                           json={"kind": "dungeon", "activity": "Nope"}).status_code == 409
        assert client.post("/api/demo/simulate", json={"kind": "raid"}).status_code == 422

        checked = client.post("/api/demo/check", json={"goal_id": "prophecy:solo"}).json()
        assert "prophecy:solo" in checked["added"] and "prophecy:clear" in checked["added"]
        goals = {g["id"]: g for g in client.get("/api/demo/state").json()["goals"]}
        assert goals["prophecy:solo"]["manual"] and goals["prophecy:clear"]["status"] == "implied"
        assert client.post("/api/demo/check",
                           json={"goal_id": "prophecy:solo", "checked": False}).json()["removed"]
        assert client.post("/api/demo/check", json={"goal_id": "nope:clear"}).status_code == 404

        granted = client.post("/api/demo/grant-bond", json={"companion": "engram"})
        assert granted.status_code == 200
        engram = next(c for c in client.get("/api/demo/state").json()["companions"]
                      if c["id"] == "engram")
        assert engram["max"] is True
        assert client.post("/api/demo/grant-bond", json={"companion": "nope"}).status_code == 409

        assert client.post("/api/demo/reset-board").status_code == 200
        assert client.post("/api/demo/return-expeditions").json()["message"].startswith("Brought 0")
        # Core's own guard: the test database isn't demo.sqlite, so it won't be wiped
        assert client.post("/api/demo/seed").status_code == 409


def test_simulated_runs_credit_whoever_is_equipped_now():
    from lightlings.core.bond import record_equip, run_awards
    from lightlings.core.db import CompanionEquip

    now = utcnow()
    link_account(tracking_started_at=now - timedelta(days=7), membership_id=DEMO_MEMBERSHIP_ID)
    with session_scope() as db:
        db.add(CompanionEquip(companion_id="chicken", equipped_at=now - timedelta(days=7)))
    first = simulate_run("lost-sector", time_played=20 * 60)["bond_award"]
    with session_scope() as db:
        record_equip(db, "engram")
    # Started 25 minutes ago - before the swap, and before the first run started too
    second = simulate_run("lost-sector", time_played=25 * 60)["bond_award"]

    assert (first.companion_id, second.companion_id) == ("chicken", "engram")
    with session_scope() as db:
        credited = {a.instance_id: a.companion_id for a in run_awards(db)}
    assert credited == {first.instance_id: "chicken", second.instance_id: "engram"}
