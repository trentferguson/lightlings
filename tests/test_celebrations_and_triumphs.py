import logging
from datetime import datetime, timedelta
from pathlib import Path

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
from lightlings.core.trinkets import get_trinkets
from lightlings.core.triumphs import (
    TitleError,
    check_objectives,
    current_title,
    get_icons,
    load_icons,
    load_seals,
    seal_views,
    set_title,
)
from lightlings.core.wishes import GIFT_WISH_ID

from .conftest import REPO_CONTENT_DIR, link_account, load_shipped_content

SEALS = REPO_CONTENT_DIR / "triumphs" / "seals.yaml"
# The original three seals, frozen: the tests below count their objectives, and the
# shipped ones change whenever the Seal Sheet is synced
TEST_SEALS = Path(__file__).parent / "fixtures" / "seals.yaml"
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
    load_seals(TEST_SEALS)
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
    assert {t["id"] for t in view["trinkets_gifted"]} == {
        t.id for t in get_trinkets() if t.gift_level and 1 < t.gift_level <= level_up["to_level"]}
    assert "old-ghost-shell" in {t["id"] for t in view["trinkets_gifted"]}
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
    # Every shipped seal loads (none skipped) and every objective can be completed
    import yaml

    from lightlings.core.expeditions import load_expeditions
    from lightlings.core.habitats import load_habitats
    from lightlings.core.wishes import load_wishes

    load_habitats(REPO_CONTENT_DIR / "habitats" / "habitats.yaml")
    load_wishes(REPO_CONTENT_DIR / "wishes" / "wishes.yaml")
    load_expeditions(REPO_CONTENT_DIR / "expeditions" / "expeditions.yaml")
    shipped = [s["id"] for s in yaml.safe_load(SEALS.read_text(encoding="utf-8"))["seals"]]
    with caplog.at_level(logging.WARNING):
        assert [s.id for s in load_seals(SEALS)] == shipped
        with session_scope() as db:
            check_objectives(db)
    assert "Skipping seal" not in caplog.text and "can't be completed" not in caplog.text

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
        check_objectives(db)
    assert "can't be completed" in caplog.text


def test_seal_icons_come_from_icons_yaml(tmp_path, caplog):
    load_seals(SEALS)
    assert set(get_icons()) >= {s.icon for s in load_seals(SEALS)}

    path = tmp_path / "icons.yaml"
    path.write_text(
        "icons:\n  ok: [" + ", ".join(['"' + "X" * 15 + '"'] * 15) + "]\n"
        "  short: [\"XXX\"]\n  odd: [" + ", ".join(['"' + "?" * 15 + '"'] * 15) + "]\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.ERROR):
        assert list(load_icons(path)) == ["ok"]
    assert "'short'" in caplog.text and "'odd'" in caplog.text

    seals = tmp_path / "seals.yaml"
    seals.write_text(
        "seals:\n  - {id: s, name: S, title: S, color: '#FFFFFF', icon: teapot,\n"
        "     objectives: [{name: A, description: a, type: prestige}]}\n",
        encoding="utf-8",
    )
    caplog.clear()
    with caplog.at_level(logging.ERROR):
        assert load_seals(seals) == []
    assert "unknown icon 'teapot'" in caplog.text

    # Views carry the art itself, so the app can draw icons it has never heard of
    load_seals(SEALS)
    with session_scope() as db:
        view = seal_views(db)[0]
    assert view["art"] == get_icons()[view["icon"]]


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
        load_seals(TEST_SEALS)  # startup loaded the shipped ones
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


NEW_TYPES = """
seals:
  - {id: a, name: A, title: A, color: '#FFFFFF', icon: gem,
     objectives: [{name: Bounty, description: x, type: bounties}]}
  - {id: b, name: B, title: B, color: '#FFFFFF', icon: gem,
     objectives: [{name: Prestige, description: x, type: prestige}]}
  - id: social
    name: Social
    title: Social
    color: '#FFFFFF'
    icon: heart
    objectives:
      - {name: Menagerie, description: x, type: companions, level: 2, count: all}
      - {name: Pals, description: x, type: companions, level: 2, count: 2}
      - {name: Squad, description: x, type: friendship, tier: squadmates}
      - {name: Squads, description: x, type: friendship, tier: Squadmates, count: 2}
      - {name: Full Sky, description: x, type: wish_days, per_day: 3}
      - {name: Streak, description: x, type: wish_days, per_day: 3, count: 2, in_a_row: true}
  - {id: capstone, name: C, title: C, color: '#FFFFFF', icon: gem,
     objectives: [{name: Two, description: x, type: seals, count: 2},
                  {name: Just A, description: x, type: seals, seals: [a]}]}
  - {id: loop, name: L, title: L, color: '#FFFFFF', icon: gem,
     objectives: [{name: Meta, description: x, type: seals, seals: [capstone]}]}
"""


def test_companion_friendship_wish_day_and_seal_objectives(tmp_path, caplog):
    from lightlings.core.bond import bond_cost
    from lightlings.core.db import BountyClaim, Expedition

    path = tmp_path / "seals.yaml"
    path.write_text(NEW_TYPES, encoding="utf-8")
    with caplog.at_level(logging.ERROR):
        # A seal counting a seal that itself counts seals is refused (no loops)
        assert [s.id for s in load_seals(path)] == ["a", "b", "social", "capstone"]
    assert "Skipping seal 'loop'" in caplog.text
    roster = len(get_companions())
    assert progress("social") == ([(0, roster), (0, 2), (0, 3), (0, 2), (0, 3), (0, 2)], False)

    with session_scope() as db:
        # Bond 2 for everyone but the last companion (gifts count for Bond, not wishes)
        for i, c in enumerate(get_companions()[:-1]):
            db.add(WishClaim(day_start=datetime(2000, 1, 1) + timedelta(days=i), index=0,
                             wish_id=GIFT_WISH_ID, companion_id=c.id, bond_xp=bond_cost(1)))
        # chicken + engram out together three times, chicken + crow twice
        for day, team in enumerate([["chicken", "engram"]] * 3 + [["chicken", "crow"]] * 2):
            sent = datetime(2026, 1, 1) + timedelta(days=day)
            db.add(Expedition(day_start=sent, slot=0, content_id="duality", kind="dungeon",
                              companion_ids=team, sent_at=sent, base_returns_at=sent,
                              chance=0.5, success=day % 2 == 0, bond_xp=10, report=[],
                              collected_at=sent))
        # Three wishes on two days back to back, then two on a later one
        for day, count in ((0, 3), (1, 3), (5, 2)):
            for index in range(count):
                db.add(WishClaim(day_start=datetime(2026, 2, 1) + timedelta(days=day),
                                 index=index, wish_id="sunny-day", companion_id="chicken",
                                 bond_xp=1))
    objectives, complete = progress("social")
    assert objectives == [(roster - 1, roster), (2, 2), (3, 3), (1, 2), (3, 3), (2, 2)]
    assert not complete

    # Seals objectives count only ordinary seals, and the capstone waits for them
    assert progress("capstone") == ([(0, 2), (0, 1)], False)
    with session_scope() as db:
        db.add(BountyClaim(week_start=datetime(2026, 1, 6), bounty_id="sectors",
                           companion_id="chicken", bond_xp=1))
    assert progress("capstone") == ([(1, 2), (1, 1)], False)

    # Startup checks: a missing tier, too many wishes a day, too many companions
    path.write_text(
        "seals:\n  - {id: s, name: S, title: S, color: '#FFFFFF', icon: gem, objectives: [\n"
        "     {name: T, description: x, type: friendship, tier: Soulmates},\n"
        "     {name: W, description: x, type: wish_days, per_day: 99},\n"
        "     {name: C, description: x, type: companions, level: 2, count: 99}]}\n",
        encoding="utf-8")
    load_seals(path)
    caplog.clear()
    with caplog.at_level(logging.WARNING), session_scope() as db:
        check_objectives(db)
    for why in ("no friendship tier is called 'Soulmates'", "wishes can be granted a day",
                "there are only"):
        assert why in caplog.text

    # `all` is for companions only
    path.write_text("seals:\n  - {id: s, name: S, title: S, color: '#FFFFFF', icon: gem,\n"
                    "     objectives: [{name: W, description: x, type: wishes, count: all}]}\n",
                    encoding="utf-8")
    assert load_seals(path) == []


UNLOCKS = """
seals:
  - id: curator
    name: Curator
    title: Curator
    color: '#FFFFFF'
    icon: gem
    objectives:
      - {name: Family, description: x, type: companions_unlocked, count: 7}
      - {name: Homes, description: x, type: habitats, count: 4}
      - {name: Wardrobe, description: x, type: skins, count: 10}
      - {name: Traits, description: x, type: traits, count: 21}
"""


def test_unlock_objectives_count_companions_habitats_skins_and_traits(tmp_path, monkeypatch,
                                                                      caplog):
    from types import SimpleNamespace

    from lightlings.core import triumphs
    from lightlings.core.bond import bond_cost
    from lightlings.core.habitats import get_habitats, load_habitats

    load_habitats(REPO_CONTENT_DIR / "habitats" / "habitats.yaml")
    path = tmp_path / "seals.yaml"
    path.write_text(UNLOCKS, encoding="utf-8")
    load_seals(path)

    # Level 1: Chicken and Engram, the two starter habitats, no skins yet, and only the
    # two unlocked companions' signature traits (locked companions' don't count)
    assert progress("curator")[0] == [(2, 7), (2, 4), (0, 10), (2, 21)]

    # Chicken at Bond 6 unlocks both its colors and its second trait
    with session_scope() as db:
        db.add(WishClaim(day_start=datetime(2000, 1, 1), index=0, wish_id=GIFT_WISH_ID,
                         companion_id="chicken",
                         bond_xp=sum(bond_cost(level) for level in range(1, 6))))
    assert progress("curator")[0] == [(2, 7), (2, 4), (2, 10), (3, 21)]

    # Level 15 brings Crow and Falcon (their signature traits) and the last habitat
    monkeypatch.setattr(triumphs, "current_level", lambda db: SimpleNamespace(level=15))
    assert progress("curator")[0] == [(4, 7), (4, 4), (2, 10), (5, 21)]

    # Asking for more than exist is warned about at startup. Skins grow with the content;
    # the ones a seal unlocks don't count (seals never wait on seals).
    skins = sum(1 for c in get_companions() for v in c.variants if v.seal is None)
    roster, habitats = len(get_companions()), len(get_habitats())
    path.write_text(UNLOCKS.replace("count: 7", f"count: {roster + 1}")
                    .replace("count: 4", f"count: {habitats + 1}")
                    .replace("count: 10", f"count: {skins + 1}").replace("count: 21", "count: 22"),
                    encoding="utf-8")
    load_seals(path)
    caplog.clear()
    with caplog.at_level(logging.WARNING), session_scope() as db:
        check_objectives(db)
    for why in (f"only {roster} companions", f"only {habitats} habitats", f"only {skins} skins",
                "only 21 traits"):
        assert why in caplog.text


EVERYTHING = """
seals:
  - id: curator
    name: Curator
    title: Curator
    color: '#FFFFFF'
    icon: gem
    objectives:
      - {name: Halls, description: x, type: goals, kind: dungeon, variant: clear, count: all}
      - {name: Cabinet, description: x, type: trinkets, count: all}
      - {name: Exotics, description: x, type: trinkets, rarity: exotic, count: all}
      - {name: Family, description: x, type: companions_unlocked, count: all}
      - {name: Homes, description: x, type: habitats, count: all}
      - {name: Wardrobe, description: x, type: skins, count: all}
      - {name: Traits, description: x, type: traits, count: all}
"""


def test_count_all_follows_the_content(tmp_path, monkeypatch):
    from lightlings.core import triumphs
    from lightlings.core.db import Content
    from lightlings.core.habitats import get_habitats, load_habitats

    load_habitats(REPO_CONTENT_DIR / "habitats" / "habitats.yaml")
    path = tmp_path / "seals.yaml"
    path.write_text(EVERYTHING, encoding="utf-8")
    load_seals(path)
    targets = lambda: [t for _, t in progress("curator")[0]]  # noqa: E731
    from lightlings.core.trinkets import get_trinkets

    trinkets = get_trinkets()
    exotics = sum(1 for t in trinkets if t.rarity == "exotic")
    skins = sum(1 for c in get_companions() for v in c.variants if v.seal is None)
    assert targets() == [
        11, len(trinkets), exotics, len(get_companions()), len(get_habitats()), skins, 21]

    complete("shattered-throne:clear")
    assert progress("curator")[0][0] == (1, 11)
    # A vaulted dungeon leaves both sides, so "every dungeon" stays possible
    with session_scope() as db:
        db.get(Content, "shattered-throne").available = False
    assert progress("curator")[0][0] == (0, 10)

    # New content raises the target, reopening a finished objective
    habitats = get_habitats()
    extra = habitats[-1].model_copy(update={"id": "new-home", "unlock_level": 1})
    monkeypatch.setattr(triumphs, "get_habitats", lambda: [*habitats, extra])
    assert targets()[4] == len(habitats) + 1


def test_companions_prestiged_counts_each_companion(tmp_path, caplog):
    from lightlings.core.db import CompanionPrestige

    path = tmp_path / "seals.yaml"
    path.write_text("""
seals:
  - id: devoted
    name: Devoted
    title: Devoted
    color: '#FFFFFF'
    icon: heart
    objectives:
      - {name: Everyone, description: x, type: companions_prestiged, times: 1, count: all}
      - {name: Favorite, description: x, type: companions_prestiged, times: 3}
      - {name: Two twice, description: x, type: companions_prestiged, times: 2, count: 2}
""", encoding="utf-8")
    load_seals(path)
    roster = len(get_companions())
    assert progress("devoted")[0] == [(0, roster), (0, 3), (0, 2)]

    # Chicken three times, Engram twice, Crow once: the total (6) is what `prestige`
    # counts, but these ask about each companion
    with session_scope() as db:
        for companion, times in (("chicken", 3), ("engram", 2), ("crow", 1)):
            for _ in range(times):
                db.add(CompanionPrestige(companion_id=companion, bond_xp_at=0))
    assert progress("devoted")[0] == [(3, roster), (3, 3), (2, 2)]

    path.write_text("seals:\n  - {id: s, name: S, title: S, color: '#FFFFFF', icon: gem,\n"
                    "     objectives: [{name: P, description: x, type: companions_prestiged,"
                    " times: 1, count: 99}]}\n", encoding="utf-8")
    load_seals(path)
    caplog.clear()
    with caplog.at_level(logging.WARNING), session_scope() as db:
        check_objectives(db)
    assert f"there are only {roster} companions" in caplog.text
    # `times` is required, and at least 1
    for bad in ("", ", times: 0"):
        path.write_text("seals:\n  - {id: s, name: S, title: S, color: '#FFFFFF', icon: gem,\n"
                        f"     objectives: [{{name: P, description: x, type: companions_prestiged"
                        f"{bad}}}]}}\n", encoding="utf-8")
        assert load_seals(path) == []
