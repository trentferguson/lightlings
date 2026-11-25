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
