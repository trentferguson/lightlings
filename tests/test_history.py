from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from lightlings.core.catalog import load_catalog, parse_catalog
from lightlings.core.db import (
    ActivityRun,
    BungieAccount,
    CompanionEquip,
    Completion,
    RecordState,
    session_scope,
)
from lightlings.core.db.preferences import get_preference, set_preference
from lightlings.core.habitats import load_habitats
from lightlings.core.history import HistoryModeError, history_preview, set_history_mode
from lightlings.core.matcher import run_matcher
from lightlings.core.triumphs import load_seals
from lightlings.web.app import app

from .conftest import REPO_CONTENT_DIR, link_account, load_shipped_content

TRACKING_STARTED = datetime(2026, 11, 1)
AFTER = datetime(2026, 11, 10)

GRASP_SOLO_FLAWLESS = 3718971745
GRASP_STANDARD = 4078656646
SHATTERED_SOLO = 3899996566
SHATTERED_THRONE_ACTIVITY = 2032534090


@pytest.fixture(autouse=True)
def setup():
    load_catalog(REPO_CONTENT_DIR)
    link_account(tracking_started_at=TRACKING_STARTED)


def fresh():
    with session_scope() as db:
        db.get(BungieAccount, 1).history_mode = "fresh"


def add_record(record_hash, before_tracking=True, first_completed_at=None, character_id=0):
    with session_scope() as db:
        db.add(RecordState(
            record_hash=record_hash, character_id=character_id, state=0, completed=True,
            completed_before_tracking=before_tracking, first_completed_at=first_completed_at,
        ))


def add_run(instance_id, period, activity_hash, players=None, fireteam_deaths=None,
            from_start=None):
    with session_scope() as db:
        db.add(ActivityRun(
            instance_id=instance_id, character_id=111, activity_hash=activity_hash,
            period=period, completed=True, player_count=players,
            fireteam_deaths=fireteam_deaths, started_from_beginning=from_start,
        ))


def completed() -> dict[str, Completion]:
    with session_scope() as db:
        return {c.goal_id: c for c in db.query(Completion).all()}


def test_catalog_resolves_run_checks_for_triumph_goals_only():
    goals = {g["id"]: g for g in parse_catalog(REPO_CONTENT_DIR).goals}
    prophecy = goals["prophecy:solo_flawless"]["run_check"]
    assert prophecy["solo"] and prophecy["flawless"] and 1077850348 in prophecy["hashes"]
    # Of the clear goal's hashes when it has some
    assert goals["shattered-throne:solo"]["run_check"] == {
        "hashes": [SHATTERED_THRONE_ACTIVITY], "solo": True, "flawless": False}
    exodus = goals["ls-exodus-garden-2a:master_solo_flawless"]
    assert exodus["run_check"]["hashes"] == goals["ls-exodus-garden-2a:master"]["activity_hashes"]
    assert goals["shattered-throne:clear"]["run_check"] is None        # already run-based
    assert goals["ls-the-conflux:master_solo_flawless"]["run_check"] is None  # manual-only
    assert goals["zero-hour:legend"]["run_check"] is None              # no rule
    assert goals["dist-cache-chaser:complete"]["run_check"] is None    # no runs to check


def test_catalog_rejects_a_run_rule_of_an_unknown_variant(content_dir):
    folder = content_dir(dungeons="""
variants:
  clear: { xp: 50, run: { of: normal } }
dungeons:
  - id: x
    name: X
    goals:
      clear: { record: 1 }
""")
    with pytest.raises(ValueError, match="unknown 'normal'"):
        parse_catalog(folder)


def test_fresh_mode_ignores_everything_from_before_tracking():
    add_record(GRASP_SOLO_FLAWLESS)                                    # done long ago
    add_run(1, datetime(2019, 3, 1), SHATTERED_THRONE_ACTIVITY)
    add_record(SHATTERED_SOLO, before_tracking=False, first_completed_at=AFTER)
    run_matcher()
    assert "grasp-of-avarice:solo_flawless" in completed()
    assert completed()["shattered-throne:clear"].completed_at == datetime(2019, 3, 1)

    fresh()
    result = run_matcher()
    assert "grasp-of-avarice:solo_flawless" in result.removed
    # A triumph first seen after tracking still counts, and implies the clear
    assert set(completed()) == {"shattered-throne:solo", "shattered-throne:clear"}

    # A replay after tracking dates the clear to it
    add_run(2, AFTER, SHATTERED_THRONE_ACTIVITY)
    run_matcher()
    clear = completed()["shattered-throne:clear"]
    assert (clear.completed_at, clear.before_tracking, clear.implied_by) == (AFTER, False, None)


def test_fresh_mode_counts_a_character_triumph_earned_again_on_a_new_character():
    spire_clear = 1584772332
    add_record(spire_clear, character_id=111)
    fresh()
    run_matcher()
    assert completed() == {}
    add_record(spire_clear, character_id=222, before_tracking=False, first_completed_at=AFTER)
    run_matcher()
    assert completed()["spire-of-the-watcher:clear"].evidence == {
        "record_hash": spire_clear, "character_id": 222}


def test_fresh_mode_earns_triumph_goals_again_from_runs():
    add_record(GRASP_SOLO_FLAWLESS)
    fresh()
    add_run(1, AFTER, GRASP_STANDARD, players=3, fireteam_deaths=2, from_start=True)
    run_matcher()
    assert set(completed()) == {"grasp-of-avarice:clear"}

    # Solo, but no PGCR yet: flawless waits for it
    add_run(2, datetime(2026, 11, 11), GRASP_STANDARD, players=1)
    run_matcher()
    assert set(completed()) == {"grasp-of-avarice:clear", "grasp-of-avarice:solo"}

    with session_scope() as db:
        run = db.get(ActivityRun, (2, 111))
        run.fireteam_deaths, run.started_from_beginning = 0, True
    run_matcher()
    top = completed()["grasp-of-avarice:solo_flawless"]
    assert top.evidence == {"instance_id": 2, "character_id": 111, "run_check": True}
    assert set(completed()) == {f"grasp-of-avarice:{v}" for v in
                                ("clear", "solo", "flawless", "solo_flawless")}
    # The clear keeps its own, earlier run
    assert completed()["grasp-of-avarice:clear"].completed_at == AFTER


def test_run_checks_are_fresh_mode_only():
    add_run(1, AFTER, GRASP_STANDARD, players=1, fireteam_deaths=0, from_start=True)
    run_matcher()
    assert completed() == {}


def test_fresh_mode_counts_nothing_before_the_first_sync():
    link_account(membership_id=501)  # a switch: tracking hasn't started
    fresh()
    add_run(1, AFTER, SHATTERED_THRONE_ACTIVITY)
    run_matcher()
    assert completed() == {}


def test_switching_modes_rematches_settles_celebrations_and_follows_the_companion():
    load_shipped_content(unlock_all=False)
    habitats = load_habitats(REPO_CONTENT_DIR / "habitats" / "habitats.yaml")
    starters = sum(h.unlock_level <= 1 for h in habitats)
    load_seals(REPO_CONTENT_DIR / "triumphs" / "seals.yaml")
    for record_hash in (GRASP_SOLO_FLAWLESS, 3205009787, 3950599483):  # three solo flawlesses
        add_record(record_hash)
    run_matcher()
    with session_scope() as db:
        preview = history_preview(db)
        full_level = preview["full"]["level"]
        assert full_level >= 8  # crow's unlock level
        assert preview["full"]["completions"] == 12
        assert (preview["fresh"]["level"], preview["fresh"]["completions"]) == (1, 0)
        assert preview["fresh"]["companions"] < preview["full"]["companions"]
        # Fresh mode starts at level 1: only the starter habitats
        assert preview["fresh"]["habitats"] == starters < preview["full"]["habitats"]
    # Celebrated at the full level, with a companion that fresh mode locks
    set_preference("celebrations_seen:500", {"level": full_level, "bond": {}, "bounties": {},
                                             "seals": ["not-a-real-seal"]})
    set_preference("active_companion", {"companion_id": "crow", "variant_id": "original"})

    set_history_mode("fresh")
    assert completed() == {}
    seen = get_preference("celebrations_seen:500")
    assert (seen["level"], seen["seals"]) == (1, [])
    with session_scope() as db:
        latest = db.query(CompanionEquip).order_by(CompanionEquip.equipped_at.desc()).first()
        assert latest.companion_id == "chicken"

    # Importing history later: arrives already seen, and the jump celebrates as a level-up
    set_history_mode("full")
    assert all(c.seen_at is not None for c in completed().values())
    assert get_preference("celebrations_seen:500")["level"] == 1

    with pytest.raises(HistoryModeError):
        set_history_mode("partial")


def test_history_endpoints():
    with TestClient(app) as client:
        assert client.get("/api/summary").json()["history_mode"] is None
        view = client.get("/api/settings/history").json()
        assert view["mode"] is None and set(view["preview"]) == {"full", "fresh"}
        assert client.get("/api/settings/history?preview=false").json() == {
            "mode": None, "preview": None}

        assert client.put("/api/settings/history", json={"mode": "sideways"}).status_code == 422
        view = client.put("/api/settings/history", json={"mode": "fresh"}).json()
        assert view["mode"] == "fresh"
        assert client.get("/api/summary").json()["history_mode"] == "fresh"


def test_account_endpoint():
    with TestClient(app) as client:
        view = client.get("/api/settings/account").json()
    assert view == {"display_name": "Tester#0001", "platform": "Steam",
                    "tracking_started_at": "2026-11-01T00:00:00Z"}
