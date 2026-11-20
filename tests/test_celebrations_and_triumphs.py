import logging
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from lightlings.core.bounties import load_bounties
from lightlings.core.celebrations import acknowledge, pending
from lightlings.core.companions import get_companions
from lightlings.core.db import (
    ActivityRun,
    BountyClaim,
    Completion,
    Goal,
    ManualCheck,
    WishClaim,
    session_scope,
    utcnow,
)
from lightlings.core.db.preferences import get_preference
from lightlings.core.matcher import run_matcher
from lightlings.core.triumphs import (
    TitleError,
    check_catalog,
    current_title,
    load_seals,
    seal_views,
    set_title,
)
from lightlings.core.wishes import GIFT_WISH_ID

from .conftest import REPO_CONTENT_DIR, link_account, load_shipped_content

SEALS = REPO_CONTENT_DIR / "triumphs" / "seals.yaml"
LONE_WOLF = ["duality:solo_flawless"] + [
    f"{ls}:master_solo_flawless" for ls in ("ls-the-conflux", "ls-the-rift", "ls-exodus-garden-2a")]

POOL = """
weekly_count: 1
bounties:
  - id: sectors
    name: Sectors
    description: Complete a lost sector.
    count: 1
    bond_xp: 250
    match: { modes: [87] }
"""


@pytest.fixture(autouse=True)
def setup(tmp_path):
    load_shipped_content(unlock_all=False)
    load_seals(SEALS)
    pool = tmp_path / "bounties.yaml"
    pool.write_text(POOL, encoding="utf-8")
    load_bounties(pool)
    link_account(tracking_started_at=utcnow() - timedelta(days=7))


def look():
    with session_scope() as db:
        return pending(db)


def ack(view, **overrides):
    payload = {
        "goal_ids": [c["goal_id"] for c in view["completions"]],
        "level": view["level_up"]["to_level"] if view["level_up"] else None,
        "bond_levels": {b["companion_id"]: b["to_level"] for b in view["bond_ups"]},
        "bounty_ids": [b["id"] for b in view["bounties_ready"]],
        "week_start": view["week_start"],
    } | overrides
    with session_scope() as db:
        acknowledge(db, **payload)


def found(*goal_ids, seen):
    now = utcnow()
    with session_scope() as db:
        for goal_id in goal_ids:
            db.add(Completion(goal_id=goal_id, completed_at=now, source="verified",
                              before_tracking=False, created_at=now,
                              seen_at=now if seen else None))


def is_empty(view):
    return not (view["completions"] or view["bounties_ready"] or view["bond_ups"]
                or view["level_up"] or view["companions_unlocked"])


def test_completions_show_until_the_app_acknowledges_them():
    # The first look is a baseline: progress you already had doesn't replay
    found("grasp-of-avarice:solo_flawless", "duality:solo_flawless", seen=True)
    assert is_empty(look())

    found("ls-perdition:master", "ls-bunker-e15:master", seen=False)
    view = look()
    assert {c["goal_id"] for c in view["completions"]} == {"ls-perdition:master",
                                                         "ls-bunker-e15:master"}
    ack(view, goal_ids=["ls-perdition:master"])  # the app only got to show one
    assert [c["goal_id"] for c in look()["completions"]] == ["ls-bunker-e15:master"]
    ack(look())
    assert is_empty(look())


def test_level_bond_and_bounty_moments():
    look()  # baseline at level 1
    with session_scope() as db:
        dungeon_goals = [g for (g,) in db.query(Goal.id).filter(Goal.content_id.in_(
            ["grasp-of-avarice", "duality", "prophecy", "spire-of-the-watcher"]))]
        db.add(BountyClaim(bounty_id="x", week_start=utcnow(), companion_id="engram",
                           bond_xp=250))  # Bond 1 -> 2
        db.add(ActivityRun(instance_id=1, character_id=1, mode=87, activity_hash=1,
                           period=utcnow(), completed=True, deaths=0))
    found(*dungeon_goals, seen=True)  # 1,500 XP: past level 10

    view = look()
    level_up = view["level_up"]
    assert level_up["from_level"] == 1 and level_up["to_level"] >= 10
    assert {c["id"] for c in view["companions_unlocked"]} == {
        c.id for c in get_companions() if 1 < c.unlock_level <= level_up["to_level"]}
    [bond_up] = view["bond_ups"]
    assert (bond_up["companion_id"], bond_up["from_level"], bond_up["to_level"]) == ("engram", 1, 2)
    assert bond_up["variants_unlocked"] == [{"id": "uncommon", "name": "Uncommon"}]
    assert [b["id"] for b in view["bounties_ready"]] == ["sectors"]
    ack(view)
    assert is_empty(look())


def test_seen_markers_are_per_account_and_ignore_junk():
    view = look()
    # Only real companions, bounties and seals are stored, so junk can't pile up
    ack(view, bond_levels={"not-a-companion": 5}, bounty_ids=["sectors", "nope"],
        seal_ids=["nope"])
    seen = get_preference("celebrations_seen:500")
    assert "not-a-companion" not in seen["bond"]
    assert list(seen["bounties"].values()) == [["sectors"]]
    assert "nope" not in seen.get("seals", [])

    found("grasp-of-avarice:solo_flawless", seen=True)
    ack(look())  # account 500 has seen its level-up
    link_account(membership_id=600)  # a new account wipes data and gets its own baseline
    assert look()["level_up"] is None


def complete(*goal_ids):
    with session_scope() as db:
        for goal_id in goal_ids:
            db.add(ManualCheck(goal_id=goal_id, checked_at=datetime(2026, 1, 1)))
    run_matcher()


_days = iter(range(1000))


def claim_wish(wish_id="sunny-day", xp=50):
    with session_scope() as db:
        db.add(WishClaim(day_start=datetime(2001, 1, 1) + timedelta(days=next(_days)), index=0,
                         wish_id=wish_id, companion_id="chicken", bond_xp=xp))


def progress(seal_id):
    with session_scope() as db:
        seal = next(s for s in seal_views(db) if s["id"] == seal_id)
    return [(o["progress"], o["target"]) for o in seal["objectives"]], seal["complete"]


def test_seal_definitions_are_checked(tmp_path, caplog):
    assert [s.id for s in load_seals(SEALS)] == ["lone-wolf", "kindred", "wayfinder"]
    with caplog.at_level(logging.WARNING), session_scope() as db:
        check_catalog(db)
    assert "can't be completed" not in caplog.text

    path = tmp_path / "seals.yaml"
    good = ("  - {id: ok, name: Ok, title: Ok, color: '#FFFFFF', icon: gem,\n"
            "     objectives: [{name: A, description: a, type: prestige}]}\n")
    for objective, problem in [
        ("type: goals, kind: dungeon", "need ['variant']"),
        ("type: wishes, kind: dungeon", "don't take ['kind']"),
        ("type: hugs", "type"),
        ("type: wishes, count: 0", "at least 1"),
    ]:
        bad = ("  - {id: bad, name: Bad, title: Bad, color: '#FFFFFF', icon: gem,\n"
               f"     objectives: [{{name: B, description: b, {objective}}}]}}\n")
        path.write_text("seals:\n" + bad + good, encoding="utf-8")
        caplog.clear()
        with caplog.at_level(logging.ERROR):
            assert [s.id for s in load_seals(path)] == ["ok"]  # skipped, not fatal
        assert "Skipping seal 'bad'" in caplog.text and problem in caplog.text

    # A goals objective naming a kind/variant pair the catalog doesn't have is warned about
    path.write_text(
        "seals:\n  - {id: s, name: S, title: S, color: '#FFFFFF', icon: gem,\n"
        "     objectives: [{name: Nope, description: x, type: goals, kind: dungeon,"
        " variant: master_solo_flawless}]}\n",
        encoding="utf-8",
    )
    load_seals(path)
    with caplog.at_level(logging.WARNING), session_scope() as db:
        check_catalog(db)
    assert "can't be completed" in caplog.text


def test_seal_progress_is_counted_from_history():
    assert progress("lone-wolf") == ([(0, 1), (0, 1), (0, 3)], False)
    complete("duality:solo_flawless")  # implies the solo clear too
    assert progress("lone-wolf")[0] == [(1, 1), (1, 1), (0, 3)]
    complete(*LONE_WOLF[1:])
    assert progress("lone-wolf")[1]

    # The demo's free Bond counts toward Bond, not toward wishes
    claim_wish(GIFT_WISH_ID, xp=7650)
    claim_wish()
    assert progress("kindred")[0] == [(10, 10), (0, 1), (1, 25)]
    for _ in range(30):
        claim_wish()
    assert progress("kindred")[0][2] == (25, 25)  # capped at the target


def test_titles_need_a_complete_seal_and_it_celebrates_once():
    with session_scope() as db:
        with pytest.raises(TitleError, match="Complete Lone Wolf"):
            set_title(db, "lone-wolf")
        with pytest.raises(TitleError, match="Unknown seal"):
            set_title(db, "nope")
        assert pending(db)["seals_completed"] == []

    complete(*LONE_WOLF)
    with session_scope() as db:
        [done] = pending(db)["seals_completed"]
        assert (done["id"], done["title"]) == ("lone-wolf", "Lone Wolf")
        acknowledge(db, goal_ids=[], level=None, bond_levels={}, bounty_ids=[],
                    week_start=None, seal_ids=["lone-wolf"])
        assert pending(db)["seals_completed"] == []
        assert set_title(db, "lone-wolf")["title"] == "Lone Wolf"
        assert current_title(db)["color"] == "#82DBFF"
        set_title(db, None)
        assert current_title(db) is None
        set_title(db, "lone-wolf")
        # A manual check removed (or a seal given a new objective) takes the title off
        db.query(ManualCheck).filter(ManualCheck.goal_id == "duality:solo_flawless").delete()
    run_matcher()
    with session_scope() as db:
        assert current_title(db) is None


def test_triumphs_api():
    from lightlings.web.app import app

    with TestClient(app) as client:
        body = client.get("/api/triumphs").json()
        assert [s["id"] for s in body["seals"]] == ["lone-wolf", "kindred", "wayfinder"]
        assert body["title"] is None
        assert body["seals"][0]["objectives"][0]["name"] == "Alone in the Dark"
        assert client.put("/api/triumphs/title", json={"seal_id": "lone-wolf"}).status_code == 409
        assert client.put("/api/triumphs/title", json={"seal_id": "nope"}).status_code == 404

        complete(*LONE_WOLF)
        worn = client.put("/api/triumphs/title", json={"seal_id": "lone-wolf"})
        assert worn.status_code == 200 and worn.json()["title"] == "Lone Wolf"
        assert client.get("/api/summary").json()["title"]["seal_id"] == "lone-wolf"
        assert client.put("/api/triumphs/title", json={"seal_id": None}).json() is None
        assert client.get("/api/summary").json()["title"] is None
