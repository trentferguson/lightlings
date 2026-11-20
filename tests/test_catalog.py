import pytest
from sqlalchemy import func

from lightlings.core.catalog import load_catalog, parse_catalog
from lightlings.core.db import (
    Completion,
    Content,
    Expedition,
    Goal,
    ManualCheck,
    session_scope,
    utcnow,
)
from lightlings.core.matcher import run_matcher, set_manual_check

from .conftest import REPO_CONTENT_DIR

LADDER = """
variants:
  clear:         { xp: 50 }
  flawless:      { xp: 75,  implies: [clear] }
  solo:          { xp: 100, implies: [clear] }
  solo_flawless: { xp: 150, implies: [solo, flawless] }

dungeons:
  - id: test-dungeon
    name: Test Dungeon
    expansion: Test
    goals:
      clear:         { activity: [111, 222] }
      flawless:      { record: 1 }
      solo:          { record: 2, xp: 999 }
      solo_flawless: { record: 3 }
  - id: partial-dungeon
    name: Partial Dungeon
    goals:
      clear:
      solo_flawless: { record: 4 }
"""

NESTED = """
variants:
  normal:    { xp: 10 }
  legendary: { xp: 25, implies: [normal] }

campaigns:
  - id: camp
    name: Campaign
    missions:
      - id: camp-one
        name: Mission One
        goals:
          normal:    { activity: [1] }
          legendary: { activity: [2] }
      - id: camp-two
        name: Mission Two
        goals:
          normal:
"""


def goal(goal_id: str) -> Goal:
    with session_scope() as db:
        return db.get(Goal, goal_id)


def test_catalog_loads_ladders_and_nested_missions(content_dir):
    stats = load_catalog(content_dir(dungeons=LADDER, campaigns=NESTED))
    assert (stats.content, stats.goals) == (5, 9)

    with session_scope() as db:
        assert db.get(Content, "test-dungeon").kind == "dungeon"
        assert db.get(Content, "test-dungeon").sort_order == 0
        assert db.get(Content, "partial-dungeon").sort_order == 1
        campaign = db.get(Content, "camp")
        assert campaign.kind == "campaign" and campaign.goals == []
        assert [m.id for m in campaign.children] == ["camp-one", "camp-two"]
        two = db.get(Content, "camp-two")
        assert (two.kind, two.parent_id, two.sort_order) == ("mission", "camp", 1)

    # implies is transitive, and skips variants the item doesn't have
    assert sorted(goal("test-dungeon:solo_flawless").implies) == [
        "test-dungeon:clear", "test-dungeon:flawless", "test-dungeon:solo"]
    assert goal("test-dungeon:clear").implies == []
    assert goal("partial-dungeon:solo_flawless").implies == ["partial-dungeon:clear"]

    clear, solo, manual = (goal(g) for g in (
        "test-dungeon:clear", "test-dungeon:solo", "partial-dungeon:clear"))
    assert (clear.verify_method, clear.activity_hashes) == ("activity", [111, 222])
    assert (solo.verify_method, solo.record_hash, solo.xp) == ("record", 2, 999)  # xp override
    assert (manual.verify_method, manual.xp) == (None, 50)


def test_reloading_flags_orphans_and_bad_yaml_is_rejected(content_dir):
    path = content_dir(dungeons=LADDER)
    load_catalog(path)
    load_catalog(path)
    stats = load_catalog(content_dir(dungeons=LADDER.split("  - id: partial-dungeon")[0]))
    assert stats.orphaned_content == ["partial-dungeon"]
    assert stats.orphaned_goals == ["partial-dungeon:clear", "partial-dungeon:solo_flawless"]
    with session_scope() as db:
        assert db.query(Goal).count() == 6  # logged, not deleted

    one_variant = "variants: { a: { xp: 1 } }\n"
    for body, message in [
        ("raids: []", "unknown top-level key"),
        ("variants: { a: { xp: 1, implies: [b] } }", "implies unknown"),
        (one_variant + "dungeons: [{ id: x, name: X, goals: { b: } }]", "unknown variants"),
        (one_variant + "dungeons: [{ id: x, name: X, goals: { a: { record: 1, activity: [2] } } }]",
         "not both"),
    ]:
        with pytest.raises(ValueError, match=message):
            load_catalog(content_dir(bad=body))


def test_shipped_catalog():
    load_catalog(REPO_CONTENT_DIR)
    with session_scope() as db:
        kinds = dict(db.query(Content.kind, func.count()).group_by(Content.kind).all())
        assert db.get(Content, "ls-perdition").location == "Europa"
    assert kinds == {
        "dungeon": 11, "campaign": 3, "mission": 23,
        "exotic_mission": 12, "lost_sector": 28, "solo_op": 7, "distortion": 11,
    }
    assert goal("shattered-throne:clear").verify_method == "activity"
    assert goal("wq-the-arrival:legendary").implies == ["wq-the-arrival:normal"]
    assert sorted(goal("zero-hour:solo_flawless").implies) == ["zero-hour:clear", "zero-hour:solo"]
    # No Expert difficulty -> no expert rung, and Master implies nothing
    assert goal("ls-the-empty-tank:master").implies == []


VARIANTS = """
variants:
  clear:         { xp: 50 }
  solo_flawless: { xp: 200, implies: [clear] }
"""

OLD = VARIANTS + """
dungeons:
  - id: old-dungeon
    name: Dungeon
    goals:
      clear:
      solo_flawless:
"""

NEW = VARIANTS + """
renames:
  old-dungeon: new-dungeon

dungeons:
  - id: new-dungeon
    name: Dungeon
    goals:
      clear:
      solo_flawless:
"""


def test_a_content_rename_moves_ticks_completions_and_expeditions(content_dir):
    load_catalog(content_dir(dungeons=OLD))
    set_manual_check("old-dungeon:solo_flawless", True)
    seen = utcnow()
    with session_scope() as db:
        db.get(Completion, "old-dungeon:solo_flawless").seen_at = seen
        db.add(Expedition(
            day_start=utcnow(), slot=0, content_id="old-dungeon", kind="dungeon",
            companion_ids=["chicken"], base_returns_at=utcnow(), chance=0.5,
            success=True, bond_xp=10, report=[],
        ))

    load_catalog(content_dir(dungeons=NEW))
    run_matcher()
    with session_scope() as db:
        assert db.get(Goal, "old-dungeon:solo_flawless") is None
        assert db.get(Content, "old-dungeon") is None
        assert db.get(ManualCheck, "new-dungeon:solo_flawless") is not None
        assert db.get(Completion, "new-dungeon:solo_flawless").seen_at == seen  # no replay
        assert db.get(Completion, "new-dungeon:clear").implied_by == "new-dungeon:solo_flawless"
        assert db.query(Expedition).one().content_id == "new-dungeon"


def test_goal_renames_and_bad_renames(content_dir):
    load_catalog(content_dir(dungeons=OLD))
    set_manual_check("old-dungeon:clear", True)
    renamed = OLD.replace("      clear:\n", "      normal:\n").replace(
        "  clear:         { xp: 50 }", "  normal:        { xp: 50 }"
    ).replace("implies: [clear]", "implies: [normal]")
    path = content_dir(dungeons=renamed + "\nrenames:\n  old-dungeon:clear: old-dungeon:normal\n")
    load_catalog(path)
    load_catalog(path)  # renames stay in the YAML; applying again does nothing
    with session_scope() as db:
        assert db.get(ManualCheck, "old-dungeon:normal") is not None
        assert db.get(Goal, "old-dungeon:clear") is None

    for renames, error in [
        ("gone: nowhere", "isn't in the catalog"),
        ("new-dungeon: new-dungeon:clear", "mixes a goal id and a content id"),
        ("a: b\n  b: a", "cycle"),
    ]:
        with pytest.raises(ValueError, match=error):
            parse_catalog(content_dir(dungeons=NEW.replace("old-dungeon: new-dungeon", renames)))
    with pytest.raises(ValueError, match="still in the catalog"):
        parse_catalog(content_dir(dungeons=NEW + "  - id: old-dungeon\n    name: Still here\n"))

    chained = NEW.replace("old-dungeon: new-dungeon",
                          "older: old-dungeon\n  old-dungeon: new-dungeon")
    catalog = parse_catalog(content_dir(dungeons=chained))
    assert catalog.content_renames == {"older": "new-dungeon", "old-dungeon": "new-dungeon"}
    assert catalog.goal_renames["older:clear"] == "new-dungeon:clear"
