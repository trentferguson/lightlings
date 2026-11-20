from datetime import datetime

import pytest

from lightlings.core.catalog import load_catalog
from lightlings.core.db import ActivityRun, Completion, Goal, RecordState, session_scope
from lightlings.core.matcher import run_matcher, set_manual_check

from .conftest import REPO_CONTENT_DIR, link_account

TRACKING_STARTED = datetime(2026, 11, 1)

GRASP_SOLO = 678858776
GRASP_SOLO_FLAWLESS = 3718971745
SHATTERED_SOLO = 3899996566
SHATTERED_THRONE_ACTIVITY = 2032534090
SPIRE_CLEAR = 1584772332  # character-scoped


@pytest.fixture(autouse=True)
def setup():
    load_catalog(REPO_CONTENT_DIR)
    link_account(tracking_started_at=TRACKING_STARTED)


def add_record(record_hash, character_id=0, before_tracking=True, first_completed_at=None):
    with session_scope() as db:
        db.add(RecordState(
            record_hash=record_hash, character_id=character_id, state=0, completed=True,
            completed_before_tracking=before_tracking, first_completed_at=first_completed_at,
        ))


def add_run(instance_id, period, completed=True, activity_hash=SHATTERED_THRONE_ACTIVITY):
    with session_scope() as db:
        db.add(ActivityRun(
            instance_id=instance_id, character_id=111, activity_hash=activity_hash,
            period=period, completed=completed,
        ))


def completion(goal_id) -> Completion | None:
    with session_scope() as db:
        return db.get(Completion, goal_id)


def test_triumphs_complete_goals_and_imply_the_lower_rungs():
    seen = datetime(2026, 11, 5, 12)
    add_record(GRASP_SOLO_FLAWLESS)                                             # before tracking
    add_record(GRASP_SOLO, before_tracking=False, first_completed_at=seen)      # after: dated
    add_record(SPIRE_CLEAR, character_id=111)                                   # character-scoped
    result = run_matcher()
    assert set(result.added) == {
        "grasp-of-avarice:clear", "grasp-of-avarice:flawless", "grasp-of-avarice:solo",
        "grasp-of-avarice:solo_flawless", "spire-of-the-watcher:clear"}

    top = completion("grasp-of-avarice:solo_flawless")
    assert (top.source, top.before_tracking, top.completed_at, top.implied_by) == (
        "verified", True, None, None)
    assert top.evidence == {"record_hash": GRASP_SOLO_FLAWLESS, "character_id": 0}
    for variant in ("clear", "flawless"):
        lower = completion(f"grasp-of-avarice:{variant}")
        assert (lower.source, lower.implied_by) == ("verified", "grasp-of-avarice:solo_flawless")
    # Own evidence beats implied
    solo = completion("grasp-of-avarice:solo")
    assert (solo.implied_by, solo.completed_at, solo.before_tracking) == (None, seen, False)

    # Idempotent, and completions go when their evidence does
    again = run_matcher()
    assert (again.added, again.removed, again.updated) == ([], [], [])
    with session_scope() as db:
        db.query(RecordState).delete()
    assert "grasp-of-avarice:solo" in run_matcher().removed
    assert completion("grasp-of-avarice:solo") is None


def test_activities_use_the_earliest_completed_run():
    # Shattered Throne: its solo triumph implies clear, but a real run gives clear a real date
    add_record(SHATTERED_SOLO)
    add_run(1, datetime(2019, 3, 1))
    add_run(2, datetime(2019, 1, 1), completed=False)  # earlier but not completed
    add_run(3, datetime(2026, 11, 3))
    with session_scope() as db:
        other = db.query(Goal).filter(Goal.verify_method == "activity",
                                      Goal.content_id != "shattered-throne").first()
        other_id, other_hash = other.id, other.activity_hashes[0]
    add_run(4, datetime(2026, 11, 3), activity_hash=other_hash)
    run_matcher()

    clear = completion("shattered-throne:clear")
    assert (clear.implied_by, clear.completed_at) == (None, datetime(2019, 3, 1))
    assert clear.evidence["instance_id"] == 1
    assert clear.before_tracking  # 2019 is before tracking started
    assert not completion(other_id).before_tracking


def test_manual_checks():
    result = set_manual_check("warlords-ruin:solo_flawless", True)
    assert len(result.added) == 4
    clear = completion("warlords-ruin:clear")
    assert (clear.source, clear.implied_by) == ("manual", "warlords-ruin:solo_flawless")
    assert len(set_manual_check("warlords-ruin:solo_flawless", False).removed) == 4
    assert completion("warlords-ruin:clear") is None

    # Verified beats manual: a manual tick upgrades, and a verified implied rung wins
    set_manual_check("grasp-of-avarice:solo", True)
    set_manual_check("grasp-of-avarice:clear", True)
    assert completion("grasp-of-avarice:solo").source == "manual"
    add_record(GRASP_SOLO)
    assert "grasp-of-avarice:solo" in run_matcher().updated
    assert completion("grasp-of-avarice:solo").source == "verified"
    clear = completion("grasp-of-avarice:clear")
    assert (clear.source, clear.implied_by) == ("verified", "grasp-of-avarice:solo")

    with pytest.raises(KeyError):
        set_manual_check("not-a-dungeon:clear", True)
