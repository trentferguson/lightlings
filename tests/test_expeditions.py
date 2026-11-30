import copy
import logging
import random
from datetime import datetime, timedelta
from itertools import count
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from lightlings.core import trinkets
from lightlings.core.bond import BondInfo, bond_xp_by_companion, bonds, load_bond_rules
from lightlings.core.bounties import week_start
from lightlings.core.companions import get_companions
from lightlings.core.db import (
    ActivityRun,
    Expedition,
    ManualCheck,
    session_scope,
    utcnow,
)
from lightlings.core.expeditions import (
    RAID_SLOT,
    Boosts,
    Carried,
    ExpeditionError,
    ExpeditionRules,
    Friends,
    FriendshipDef,
    ReportDef,
    TypeDef,
    away_until,
    board,
    bond_weight,
    collect,
    combine,
    counted_friends,
    expedition_view,
    expeditions_view,
    friend_tier,
    friends_of,
    friendship_ups,
    get_expedition_rules,
    has_specialty,
    load_expeditions,
    loot_chance,
    pair_of,
    preview,
    preview_breakdown,
    preview_friends,
    preview_trinkets,
    reopen_board,
    returns_at,
    roll_loot,
    send,
    shared_trips,
    success_parts,
    weekly_raid,
)
from lightlings.core.matcher import run_matcher
from lightlings.core.trinkets import (
    AbilityDef,
    TripContext,
    can_drop,
    collection_view,
    found_trinkets,
    load_trinkets,
    owned_trinkets,
    set_display,
    trinket_by_id,
    trinket_view,
)
from lightlings.core.wishes import day_start

from .conftest import REPO_CONTENT_DIR, link_account, load_shipped_content, unlock_everyone

# Thursday evening, after the 17:00 UTC daily reset
NOW = datetime(2026, 11, 12, 20, 0)
TODAY = day_start(NOW)
EARLIER = NOW - timedelta(days=3)


def complete(*goal_ids, when=EARLIER):
    with session_scope() as db:
        for goal_id in goal_ids:
            db.add(ManualCheck(goal_id=goal_id, checked_at=when))
    run_matcher()


@pytest.fixture(autouse=True)
def rules():
    load_shipped_content()
    link_account(tracking_started_at=EARLIER - timedelta(days=30))
    # Chicken is equipped (first by unlock order); Crow and Engram are on the bench
    complete("duality:clear", "ls-perdition:expert", "ls-the-conflux:expert",
             "wq-the-arrival:normal")
    yield
    # Tests tweak the loaded rules - put the shipped ones back
    load_expeditions(REPO_CONTENT_DIR / "expeditions" / "expeditions.yaml")
    load_trinkets(REPO_CONTENT_DIR / "trinkets")


def offers(day=TODAY):
    with session_scope() as db:
        return board(db, day)


def slot_of(kind):
    return next(o.slot for o in offers() if o.type.kind == kind)


def send_team(kind, *companion_ids, now=NOW):
    with session_scope() as db:
        return send(db, slot_of(kind), list(companion_ids), now)


def companion(companion_id):
    return next(c for c in get_companions() if c.id == companion_id)


def lost_sector_run(instance_id, when):
    with session_scope() as db:
        db.add(ActivityRun(
            instance_id=instance_id, character_id=1, activity_hash=1, mode=87,
            period=when, completed=True, deaths=0, start_seconds=0,
            time_played_seconds=600, player_count=1,
        ))


_slots = count(10)


def past_trip(*companion_ids, days_ago=1, success=True, collected=True, now=NOW):
    # An expedition from before today, already home
    back = now - timedelta(days=days_ago)
    with session_scope() as db:
        db.add(Expedition(
            day_start=day_start(back), slot=next(_slots), content_id="duality", kind="dungeon",
            companion_ids=list(companion_ids), sent_at=back - timedelta(hours=12),
            base_returns_at=back, chance=0.5, success=success, bond_xp=10, report=["."],
            loot=None, collected_at=back if collected else None,
        ))


def own(trinket_id):
    # A collected expedition that found it, with nobody on it
    day = datetime(2001, 1, 1) + timedelta(days=next(_slots))
    with session_scope() as db:
        db.add(Expedition(
            day_start=day, slot=0, content_id="duality", kind="dungeon", companion_ids=[],
            sent_at=day, base_returns_at=day, chance=1, success=True, bond_xp=0, report=[],
            collected_at=day, loot={"trinket_id": trinket_id, "rarity": "rare",
                                    "finder": "engram"},
        ))


def show(companion_id, trinket_id):
    with session_scope() as db:
        owned = set(found_trinkets(db))
        bond = bonds(db)[companion_id]
    set_display(companion_id, {"right": trinket_id}, bond, owned)


def force_loot(kind, chance=1.0):
    # Same drop chance whether they clear it or wipe, so the success roll can't matter
    rules = get_expedition_rules()
    rules.loot.failure_chance = 1
    next(t for t in rules.types if t.kind == kind).rewards.loot.chance = chance


def test_board_offers_completed_content_and_stays_put_all_day():
    first = offers()
    # Round-robin over kinds: two lost sectors are cleared, but the dungeon and the mission
    # come before doubling up
    assert {o.type.kind for o in first} == {"dungeon", "lost_sector", "mission"}
    assert all(o.content_id in {"duality", "ls-perdition", "ls-the-conflux", "wq-the-arrival"}
               for o in first)

    complete("prophecy:clear", when=NOW)  # after today's reset - joins tomorrow's board
    assert offers() == first
    get_expedition_rules().board_size = 10
    assert "prophecy" not in {o.content_id for o in offers()}
    assert "prophecy" in {o.content_id for o in offers(TODAY + timedelta(days=1))}


def test_success_chance_adds_up_piece_by_piece(monkeypatch):
    types = {t.kind: t for t in get_expedition_rules().types}
    assert has_specialty(companion("crow"), types["dungeon"])
    assert not has_specialty(companion("crow"), types["lost_sector"])
    assert has_specialty(companion("engram"), types["lost_sector"])
    assert has_specialty(companion("chicken"), types["mission"])  # specialty: any

    def breakdown(kind, team):
        with session_scope() as db:
            slot = slot_of(kind)
            parts = {p["kind"]: p["amount"] for p in preview_breakdown(db, slot, team, NOW)}
            return parts, preview(db, slot, team, NOW)

    # Dungeon: 0.50 base + half of the 0.15 two-companion bonus (both at Bond 1) + 0.10
    # Crow's specialty. Zero pieces (no friends or trinkets) are left out.
    parts, chance = breakdown("dungeon", ["crow", "engram"])
    assert parts == pytest.approx({"base": 0.50, "fireteam": 0.075, "specialty": 0.10})
    assert chance == pytest.approx(0.675) == pytest.approx(sum(parts.values()))
    assert breakdown("lost_sector", ["engram"])[1] == pytest.approx(0.90)
    with session_scope() as db:
        [fireteam] = [p for p in preview_breakdown(db, slot_of("dungeon"), ["crow", "engram"], NOW)
                      if p["kind"] == "fireteam"]
    assert fireteam["avg_bond"] == 1

    monkeypatch.setattr(get_expedition_rules().success, "cap", 0.60)
    parts, chance = breakdown("dungeon", ["crow", "engram"])
    assert chance == pytest.approx(0.60)
    assert parts["cap"] == pytest.approx(-0.075)
    assert sum(parts.values()) == pytest.approx(chance)


def bond_at(level):
    return BondInfo(level=level, total_xp=0, xp_into_level=0, xp_for_next_level=None,
                    best_level=level)


def test_the_fireteam_bonus_follows_the_curve_scaled_by_bond():
    dungeon = next(t for t in get_expedition_rules().types if t.kind == "dungeon")
    dungeon.fireteam_bonus = [0, 0.10, 0.40]
    team = [companion("engram"), companion("chicken"), companion("crow")]

    def fireteam(levels):
        parts = dict(success_parts(dungeon, team[: len(levels)], [bond_at(n) for n in levels]))
        return parts.get("fireteam", 0)

    assert bond_weight(bond_at(1)) == 0.5 and bond_weight(bond_at(10)) == 1
    assert fireteam([10]) == 0  # alone: the curve's first value
    assert fireteam([10, 10]) == pytest.approx(0.10)
    assert fireteam([10, 10, 10]) == pytest.approx(0.40)
    assert fireteam([1, 1, 1]) == pytest.approx(0.20)
    # An average, so a newcomer drags the bonus down - and who's picked first doesn't matter
    assert fireteam([10, 10, 1]) == pytest.approx(0.40 * (1 + 1 + 0.5) / 3, abs=1e-4)
    assert fireteam([1, 10, 10]) == fireteam([10, 10, 1])


def test_only_the_strongest_specialists_and_friend_pairs_count(monkeypatch):
    rules = get_expedition_rules()
    dungeon = next(t for t in rules.types if t.kind == "dungeon")
    team = [companion("crow"), companion("engram"), companion("chicken")]
    for c in team:
        monkeypatch.setattr(c, "specialty", ["dungeon"])
    bonds_ = [bond_at(1)] * 3
    squad, friends_tier, inseparable = rules.friendship.tiers
    friends = [
        Friends(pair_of("crow", "engram"), 20, inseparable),
        Friends(pair_of("chicken", "crow"), 3, squad),
        Friends(pair_of("chicken", "engram"), 9, friends_tier),
    ]

    parts = dict(success_parts(dungeon, team, bonds_, friends))
    assert parts["specialty"] == pytest.approx(2 * rules.success.specialty)
    assert parts["friends"] == pytest.approx(inseparable.success + friends_tier.success)
    assert [f.pair for f in counted_friends(friends)] == [
        pair_of("crow", "engram"), pair_of("chicken", "engram")]

    past_trip("crow", "engram")  # one trip: no tier yet, so it never counts
    with session_scope() as db:
        assert [f["counts"] for f in preview_friends(db, ["crow", "engram"], NOW)] == [False]


def test_a_type_can_set_its_own_cap_and_failure_payout():
    dungeon = next(t for t in get_expedition_rules().types if t.kind == "dungeon")
    dungeon.cap = 0.55
    with session_scope() as db:
        assert preview(db, slot_of("dungeon"), ["crow", "engram"], NOW) == pytest.approx(0.55)

    dungeon.base_success = 0.0001
    dungeon.cap = None
    dungeon.failure_bond = 0.15
    wipe = send_team("dungeon", "crow")
    assert not wipe.success and wipe.bond_xp == round(240 * 0.15)


@pytest.mark.parametrize("bonus, problem", [
    ([0, 0.15], "one value per team size"),
    ([0, 0.30, 0.15], "can't go down"),
    ([0, 0.15, 1.5], "between 0 and 1"),
])
def test_bad_fireteam_curves_are_refused(bonus, problem):
    dungeon = next(t for t in get_expedition_rules().types if t.kind == "dungeon")
    with pytest.raises(ValidationError, match=problem):
        TypeDef.model_validate({**dungeon.model_dump(), "fireteam_bonus": bonus})


def test_bad_fireteams_are_refused():
    cases = [
        ("dungeon", [], "at least one"),
        ("dungeon", ["crow", "crow"], "only go once"),
        ("lost_sector", ["crow", "engram"], "fits 1 at most"),
        ("dungeon", ["chicken"], "is with you"),
        ("dungeon", ["frog"], "Unknown companion"),
    ]
    for kind, team, problem in cases:
        with session_scope() as db, pytest.raises(ExpeditionError, match=problem):
            preview(db, slot_of(kind), team, NOW)
    companion("crow").unlock_level = 99
    with session_scope() as db, pytest.raises(ExpeditionError, match="isn't unlocked"):
        preview(db, slot_of("dungeon"), ["crow"], NOW)


def test_send_rolls_the_outcome_and_keeps_it_secret_until_they_are_back():
    rules = get_expedition_rules()
    lost_sector = rules.type_for("lost_sector")
    hours, bond = lost_sector.hours, lost_sector.rewards.bond
    expedition = send_team("lost_sector", "engram")
    assert expedition.base_returns_at == NOW + timedelta(hours=hours)
    assert expedition.chance == pytest.approx(0.90)
    assert expedition.bond_xp in (bond, round(bond * rules.failure_bond))  # full, or a wipe's share
    assert expedition.report[0].startswith("Engram")
    with session_scope() as db:
        assert away_until(db, NOW) == {"engram": NOW + timedelta(hours=hours)}
        assert away_until(db, NOW + timedelta(hours=hours + 1)) == {}
        [away] = expeditions_view(db, NOW)["expeditions"]
        [back] = expeditions_view(db, NOW + timedelta(hours=hours))["expeditions"]
        assert next(o for o in expeditions_view(db, NOW)["offers"] if o["sent"])["kind"] == (
            "lost_sector")
    assert away["status"] == "away" and away["report"] is None and away["success"] is None
    assert back["status"] == "returned" and back["report"] and back["success"] is not None

    with pytest.raises(ExpeditionError, match="already been sent"):
        send_team("lost_sector", "crow")
    with pytest.raises(ExpeditionError, match="already on an expedition"):
        send_team("dungeon", "engram")

    # A wipe still pays a share
    get_expedition_rules().types[-1].base_success = 0.0001
    wipe = send_team("dungeon", "crow")
    assert not wipe.success and wipe.bond_xp == round(240 * get_expedition_rules().failure_bond)


def test_runs_since_they_left_bring_them_home_sooner_up_to_half():
    lost_sector_run(0, NOW - timedelta(hours=1))  # before they left: doesn't count
    send_team("dungeon", "crow")  # 12 hours
    lost_sector_run(1, NOW + timedelta(hours=1))
    lost_sector_run(2, NOW + timedelta(hours=2))
    with session_scope() as db:
        [view] = expeditions_view(db, NOW + timedelta(hours=3))["expeditions"]
    assert view["runs_counted"] == 2
    assert view["returns_at"] == NOW + timedelta(hours=12, minutes=-40)

    for i in range(3, 40):  # an all-nighter can't bring them back instantly
        lost_sector_run(i, NOW + timedelta(hours=2, minutes=i))
    with session_scope() as db:
        assert away_until(db, NOW + timedelta(hours=5))["crow"] == NOW + timedelta(hours=6)


def test_collect_pays_every_companion_once_they_are_back():
    expedition = send_team("dungeon", "crow", "engram")
    with session_scope() as db:
        with pytest.raises(ExpeditionError, match="not back yet"):
            collect(db, expedition.id, NOW + timedelta(hours=1))
        assert bond_xp_by_companion(db).get("crow", 0) == 0
        collect(db, expedition.id, NOW + timedelta(hours=12))
    with session_scope() as db:
        totals = bond_xp_by_companion(db)
        assert totals["crow"] == totals["engram"] == expedition.bond_xp
        with pytest.raises(ExpeditionError, match="Already collected"):
            collect(db, expedition.id, NOW + timedelta(hours=13))
        assert expeditions_view(db, NOW + timedelta(hours=13))["expeditions"] == []


def test_testing_helpers_instant_returns_and_reopening_the_board(monkeypatch):
    from lightlings.core import expeditions
    from lightlings.core.config import AppConfig

    monkeypatch.setattr(expeditions, "load_config", lambda: AppConfig(instant_expeditions=True))
    first = send_team("dungeon", "crow")
    # Backdated, not shortened: the trip still lasted its full 12 hours
    assert first.base_returns_at - first.sent_at == timedelta(hours=12)
    with session_scope() as db:
        assert away_until(db, NOW) == {}
        assert expeditions_view(db, NOW)["expeditions"][0]["status"] == "returned"
        assert reopen_board(db, NOW) == 1
    # The same offer can go again, and the first trip is still on record
    second = send_team("dungeon", "engram")
    with session_scope() as db:
        assert reopen_board(db, NOW) == 1  # lands two days back - one is taken
        days = sorted(e.day_start for e in db.query(Expedition))
    assert days == [TODAY - timedelta(days=2), TODAY - timedelta(days=1)]
    assert first.id != second.id


def test_rules_are_checked_on_load(tmp_path, caplog):
    with pytest.raises(ValidationError, match="activty"):
        ReportDef(start=["{fireteam} went to {activty}"], success=["ok"], failure=["no"])
    categories = {c.id for c in load_bond_rules(REPO_CONTENT_DIR / "bond" / "bond.yaml").categories}
    assert all(t.categories and set(t.categories) <= categories
               for t in get_expedition_rules().types)

    with pytest.raises(ValidationError, match="must go up"):
        FriendshipDef.model_validate({"tiers": [{"at": 5, "name": "A"}, {"at": 3, "name": "B"}]})
    with pytest.raises(ValidationError, match="can use"):
        FriendshipDef.model_validate({"tiers": [{"at": 1, "name": "A", "lines": ["{c} hi"]}]})
    with pytest.raises(ValidationError, match="exactly two"):
        FriendshipDef.model_validate({"pairs": [{"companions": ["crow"], "lines": []}]})

    with pytest.raises(ValueError, match="unknown effect 'luck'"):
        AbilityDef(name="x", description="x", effect={"luck": 0.1})
    with pytest.raises(ValueError, match="above 1"):
        AbilityDef(name="x", description="x", effect={"loot_chance": 0.5})
    # Broken trinkets (missing sprite, unknown rarity, an ability below ability_rarity)
    # are skipped with a log line rather than failing the load
    (tmp_path / "trinkets.yaml").write_text(
        "rarities:\n"
        "  common: { name: Common, color: '#FFFFFF', weight: 1 }\n"
        "  rare: { name: Rare, color: '#0000FF', weight: 1 }\n"
        "ability_rarity: rare\n"
        "trinkets:\n"
        "  - { id: nope, name: Nope, rarity: common, flavor: x }\n"
        "  - { id: odd, name: Odd, rarity: mythic, flavor: x }\n"
        "  - id: pebble\n"
        "    name: Pebble\n"
        "    rarity: common\n"
        "    flavor: x\n"
        "    ability: { name: Rock, description: x, effect: { success: 0.02 } }\n",
        encoding="utf-8",
    )
    with caplog.at_level(logging.ERROR):
        assert load_trinkets(tmp_path) == []
    assert "only rare trinkets and up" in caplog.text


def test_level_gifts_are_owned_by_level_and_never_drop(tmp_path, monkeypatch):
    from lightlings.core import progress
    from lightlings.core.progression import level_for_xp

    gifts = {t.id: t.gift_level for t in trinkets.get_trinkets() if t.gift_level}
    assert gifts == {"old-ghost-shell": 7, "fireteam-banner": 41, "traveler-fragment": 50}
    for trinket_id in gifts:
        assert trinket_by_id(trinket_id).sources == []
        assert not any(can_drop(trinket_by_id(trinket_id), kind, "duality")
                       for kind in ("lost_sector", "mission", "dungeon", "raid"))

    with session_scope() as db:
        assert "old-ghost-shell" not in owned_trinkets(db, 6)
        assert owned_trinkets(db, 7) & set(gifts) == {"old-ghost-shell"}
        assert owned_trinkets(db, 50) >= set(gifts)

        # Collections shows a reached gift as found, once, with no finder
        monkeypatch.setattr(progress, "current_level", lambda db: level_for_xp(10**6))
        shell = next(t for t in collection_view(db, {})["trinkets"]
                     if t["id"] == "old-ghost-shell")
    assert (shell["found"], shell["count"], shell["first_found"]) == (True, 1, None)
    assert shell["sources"] == ["Level 7 gift"] and shell["gift_level"] == 7

    # Raids aren't catalog content, so their names come in separately
    with session_scope() as db:
        view = collection_view(db, {}, {"brass-archive": "The Brass Archive"})
    hourglass = next(t for t in view["trinkets"] if t["id"] == "cracked-hourglass")
    assert hourglass["sources"] == ["The Brass Archive raid"]

    def write(extra):
        (tmp_path / "trinkets.yaml").write_text(
            "rarities: { common: { name: Common, color: '#FFFFFF', weight: 1 } }\n"
            "trinkets:\n  - { id: pin, name: Pin, rarity: common, flavor: x, " + extra + " }\n",
            encoding="utf-8")

    for extra, problem in [("gift_level: 3, sources: [any]", "can't have sources"),
                           ("gift_level: 0", "1 or more")]:
        write(extra)
        with pytest.raises(ValueError, match=problem):
            load_trinkets(tmp_path)


def keep_only(*trinket_ids):
    # Tests that count what can drop use a fixed set, so adding content never breaks
    # them (the fixture reloads the shipped trinkets afterwards)
    trinkets._trinkets[:] = [t for t in trinkets._trinkets if t.id in trinket_ids]


ORIGINAL_THREE = ("tower-token", "ghostlight-lantern", "paracausal-shard")


def test_shipped_trinkets_and_how_they_roll():
    loaded = {t.id: t for t in trinkets.get_trinkets()}
    assert set(ORIGINAL_THREE) <= set(loaded)
    keep_only(*ORIGINAL_THREE)
    shard = loaded["paracausal-shard"]
    assert len(shard.rows) == shard.height and len(shard.rows[0]) == shard.width
    assert list(trinkets.get_rarities())[-1] == "exotic"
    assert trinket_by_id("tower-token").ability is None
    lantern = trinket_view(trinket_by_id("ghostlight-lantern"))["ability"]
    assert (lantern["effect"], lantern["value_label"], lantern["kinds"]) == ("success", "+3%", [])
    assert trinket_view(shard)["ability"]["value_label"] == "-25%"

    # Lost sectors can't drop the dungeon-only shard, so an exotic roll steps down to the
    # rare lantern; in a dungeon a huge top-tier bonus always lands the shard
    rng = random.Random(1)
    drops = {trinkets.roll(rng, kind="lost_sector", content_id="ls-perdition",
                           top_tier_bonus=1e9).id for _ in range(50)}
    assert drops == {"ghostlight-lantern"}
    assert trinkets.roll(rng, kind="dungeon", content_id="duality",
                         top_tier_bonus=1e9).id == "paracausal-shard"


def test_loot_is_rolled_at_send_and_revealed_in_stages():
    keep_only(*ORIGINAL_THREE)
    force_loot("lost_sector")
    with session_scope() as db:
        expedition = send(db, slot_of("lost_sector"), ["engram"], NOW)
        assert expedition.loot["finder"] == "engram"
        assert expedition.loot["trinket_id"] in {"tower-token", "ghostlight-lantern"}
        assert "Engram" in expedition.report[-1]  # the "found" line
        assert found_trinkets(db) == {}  # still out
        expedition_id = expedition.id

    later = NOW + timedelta(hours=4)
    with session_scope() as db:
        [away] = expeditions_view(db, NOW)["expeditions"]
        [back] = expeditions_view(db, later)["expeditions"]
    assert away["loot"] is None
    # Back: the engram's rarity and who found it, but not what it is
    assert back["loot"]["rarity"] == expedition.loot["rarity"]
    assert back["loot"]["finder"] == "Engram" and back["loot"]["trinket"] is None

    with session_scope() as db:
        collected = collect(db, expedition_id, later)
        assert expedition_view(db, collected, [], later)["loot"]["trinket"]["id"] == (
            expedition.loot["trinket_id"])
        view = collection_view(db, {"dungeon": "Dungeon"})
    assert (view["found"], view["total"]) == (1, len(trinkets.get_trinkets()))
    assert next(t for t in view["trinkets"] if t["found"])["first_found"]["finder"] == "Engram"
    shard = next(t for t in view["trinkets"] if t["id"] == "paracausal-shard")
    assert shard["sources"] == ["Dungeon expeditions"] and not shard["found"]

    force_loot("mission", chance=0)
    with session_scope() as db:
        assert send(db, slot_of("mission"), ["crow"], NOW).loot is None


def test_a_displayed_trinket_helps_its_own_fireteam():
    with session_scope() as db:
        crow_alone = preview(db, slot_of("dungeon"), ["crow"], NOW)
        engram_alone = preview(db, slot_of("dungeon"), ["engram"], NOW)
    own("ghostlight-lantern")
    show("crow", "ghostlight-lantern")
    with session_scope() as db:
        assert preview(db, slot_of("dungeon"), ["crow"], NOW) == pytest.approx(crow_alone + 0.03)
        assert preview(db, slot_of("dungeon"), ["engram"], NOW) == pytest.approx(engram_alone)
        [carried] = preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)["trinkets"]
    assert (carried["companion_id"], carried["trinket_id"]) == ("crow", "ghostlight-lantern")
    # Two companions showing the same trinket: it only works once
    show("engram", "ghostlight-lantern")
    with session_scope() as db:
        both = preview_trinkets(db, slot_of("dungeon"), ["crow", "engram"], NOW)
    assert len(both["trinkets"]) == 1

    own("paracausal-shard")
    show("crow", "paracausal-shard")
    shard = trinket_by_id("paracausal-shard")
    shard.ability.kinds = ["lost_sector"]
    with session_scope() as db:
        view = preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)
    assert (view["trinkets"], view["hours"]) == ([], 12)  # only works on its kinds
    shard.ability.kinds = []
    with session_scope() as db:
        assert preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)["hours"] == 9  # 12 x 0.75
        expedition = send(db, slot_of("dungeon"), ["crow"], NOW)
    assert expedition.base_returns_at - expedition.sent_at == timedelta(hours=9)
    assert any("Paracausal Shard" in line for line in expedition.report)


_trinket_ids = count()


def carried(companion_id="crow", active=True, rarity="exotic", **effect):
    ability = AbilityDef(name="x", description="x", effect=effect)
    n = next(_trinket_ids)
    trinket = SimpleNamespace(id=f"t{n}", name=f"T{n}", rarity=rarity, ability=ability)
    return Carried(companion(companion_id), trinket, active)


def test_abilities_combine():
    boosts = combine([carried(success=0.03), carried(success=0.05), carried(faster=0.25),
                      carried(faster=0.25), carried(loot_chance=1.2), carried(rarity_boost=0.3),
                      carried(success=0.5, active=False)])
    assert boosts == Boosts(success=0.08, loot_chance=1.2, rarity_boost=0.3, time=0.5625)
    # Of the others, the best one counts
    others = combine([carried(salvage=0.5), carried(salvage=0.65), carried(comms_relay=2),
                      carried(comms_relay=1.5), carried(rarity_floor="uncommon"),
                      carried(new_stock=True), carried("engram", honorary_specialist=True),
                      carried("chicken", friendship_bracelet=True)])
    assert (others.salvage, others.speedup, others.rarity_floor, others.new_stock) == (
        0.65, 2, "uncommon", True)
    assert (others.honorary, others.bracelets) == ({"engram"}, {"chicken"})
    lost_sector = get_expedition_rules().type_for("lost_sector")
    # 0.35 x 1.2, and never above certain
    assert loot_chance(lost_sector, boosts) == pytest.approx(0.42)
    assert loot_chance(lost_sector, Boosts(loot_chance=5)) == 1


def trip(team_size=1, specialist=False, with_friend=False, bond=1, after_wipe=False,
         when=NOW):
    return TripContext(team_size, specialist, with_friend, bond, after_wipe, when)


def test_ability_conditions_and_stacks_are_checked_on_load():
    def ability(**fields):
        return AbilityDef(name="x", description="x", **fields)

    for bad, problem in [
        ({"effect": {"success": 0.02}, "when": {"sunny": True}}, "unknown condition"),
        ({"effect": {"success": 0.02}, "when": {"hour": [22]}}, "when.hour"),
        ({"effect": {"success": 0.02}, "when": {"alone": True},
          "stacks": {"per": "teammates", "max": 0.04}}, "not both"),
        ({"effect": {"new_stock": True}, "stacks": {"per": "teammates", "max": 1}}, "can stack"),
        ({"effect": {"success": 0.02}, "stacks": {"per": "hats", "max": 0.04}}, "isn't a count"),
        ({"effect": {"new_stock": 1}}, "on or off"),
        ({"effect": {"rarity_floor": 2}}, "names a rarity"),
        ({"effect": {"salvage": 1.5}}, "between 0 and 1"),
        ({"effect": {"comms_relay": 0.5}}, "above 1"),
    ]:
        with pytest.raises(ValidationError, match=problem):
            ability(**bad)

    night = ability(effect={"success": 0.05}, when={"hour": [22, 4], "alone": True})
    assert night.condition_label() == "10pm–4am · Alone"
    assert night.applies("dungeon", trip(when=datetime(2026, 11, 12, 23)))
    assert not night.applies("dungeon", trip(when=datetime(2026, 11, 12, 12)))
    assert not night.applies("dungeon", trip(team_size=2, when=datetime(2026, 11, 12, 23)))

    # Your Friday to Monday, in your time zone
    weekend = ability(effect={"rarity_boost": 0.4}, when={"weekend": True})
    assert weekend.condition_label() == "Fri–Mon"
    assert not weekend.applies("dungeon", trip(when=NOW))  # a Thursday
    assert weekend.applies("dungeon", trip(when=NOW + timedelta(days=1)))
    assert weekend.applies("dungeon", trip(when=NOW + timedelta(days=4)))  # Monday
    assert not weekend.applies("dungeon", trip(when=NOW + timedelta(days=5)))

    horn = ability(effect={"success": 0.02}, stacks={"per": "teammates", "max": 0.05})
    assert (horn.value_label(), horn.condition_label()) == ("up to +5%", "+2% per teammate")
    assert not horn.applies("dungeon", trip(team_size=1))  # nobody to count
    assert [horn.amount(trip(team_size=n)) for n in (2, 3, 4)] == [0.02, 0.04, 0.05]
    lucky = ability(effect={"loot_chance": 1.05}, stacks={"per": "carrier_bond", "max": 1.2})
    assert [lucky.amount(trip(bond=n)) for n in (1, 3, 10)] == [1.05, 1.15, 1.2]
    assert ability(effect={"rarity_floor": "uncommon"}).value_label() == "Uncommon+"
    assert ability(effect={"salvage": 0.65}).value_label() == "65% on wipes"


def test_conditions_decide_when_a_trinket_works():
    own("ghostlight-lantern")
    show("crow", "ghostlight-lantern")
    lantern = trinket_by_id("ghostlight-lantern").ability
    lantern.when = {"alone": True}
    with session_scope() as db:
        alone = preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)
        crowd = preview_trinkets(db, slot_of("dungeon"), ["crow", "engram"], NOW)
        crowd_odds = dict(success_parts_for(db, ["crow", "engram"]))
    [works], [waits] = alone["trinkets"], crowd["trinkets"]
    assert (works["active"], works["value_label"], works["ability"]["condition"]) == (
        True, "+3%", "Alone")
    assert not waits["active"] and "trinkets" not in crowd_odds

    # After a wipe: the last report you *collected*. One still out is a secret.
    lantern.when = {"after_wipe": True}
    past_trip("engram", success=False, days_ago=2)
    past_trip("engram", success=True, days_ago=1, collected=False)
    with session_scope() as db:
        [lit] = preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)["trinkets"]
    past_trip("engram", success=True, days_ago=1)
    with session_scope() as db:
        [dim] = preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)["trinkets"]
    assert lit["active"] and not dim["active"]

    # An inactive trinket gets no report line
    lantern.when = {"alone": False}
    expedition = send_team("dungeon", "crow")
    assert not any("Ghostlight" in line for line in expedition.report)


def success_parts_for(db, companion_ids):
    return [(p["kind"], p["amount"])
            for p in preview_breakdown(db, slot_of("dungeon"), companion_ids, NOW)]


def test_honorary_specialists_and_friendship_bracelets_raise_the_odds():
    own("ghostlight-lantern")
    show("engram", "ghostlight-lantern")
    lantern = trinket_by_id("ghostlight-lantern")
    lantern.ability = AbilityDef(name="x", description="x", effect={"honorary_specialist": True})
    with session_scope() as db:
        # Engram's specialty is lost sectors - the trinket makes it one for the dungeon
        assert dict(success_parts_for(db, ["engram"]))["specialty"] == 0.10
    show("crow", "ghostlight-lantern")
    with session_scope() as db:
        assert dict(success_parts_for(db, ["crow"]))["specialty"] == 0.10  # already one

    honorary = lantern.ability
    lantern.ability = AbilityDef(name="x", description="x", effect={"friendship_bracelet": True})
    with session_scope() as db:
        # Strangers count as Squadmates, Squadmates as Friends
        assert dict(success_parts_for(db, ["crow", "engram"]))["friends"] == 0.02
    for _ in range(3):
        past_trip("crow", "engram")
    with session_scope() as db:
        assert dict(success_parts_for(db, ["crow", "engram"]))["friends"] == 0.04
        [pair] = preview_friends(db, ["crow", "engram"], NOW)
    assert pair["tier"] == "Squadmates"  # the real tier, for lines and celebrations

    lantern.ability = honorary
    expedition = send_team("dungeon", "engram")
    assert "Engram" in expedition.report[1]  # the specialist line


class FirstRoll(random.Random):
    # random() gives `first` once, then behaves normally
    def __init__(self, first):
        super().__init__(1)
        self.first = first

    def random(self):
        value, self.first = (self.first, None) if self.first is not None else (
            super().random(), None)
        return value


def test_salvage_new_stock_and_rarity_floors_shape_the_loot():
    keep_only(*ORIGINAL_THREE)
    lost_sector = next(o for o in offers() if o.type.kind == "lost_sector")
    lost_sector.type.rewards.loot.chance = 1
    team = [companion("crow")]
    with session_scope() as db:
        # A wipe usually keeps 30% of the drop chance; salvage keeps more
        assert roll_loot(db, FirstRoll(0.4), lost_sector, team, False) is None
        assert roll_loot(db, FirstRoll(0.4), lost_sector, team, False,
                         Boosts(salvage=0.5)) is not None

    rng = random.Random(3)
    # No uncommon trinkets exist, so an uncommon floor lifts every lost sector drop to rare
    drops = {trinkets.roll(rng, kind="lost_sector", content_id="ls-perdition",
                           floor="uncommon").id for _ in range(50)}
    assert drops == {"ghostlight-lantern"}

    lantern = trinket_by_id("ghostlight-lantern")
    twin = copy.copy(lantern)
    twin.id = "ghostlight-twin"
    trinkets._trinkets.append(twin)
    rolls = [trinkets.roll(rng, kind="lost_sector", content_id="ls-perdition", floor="rare",
                           owned=owned).id
             for owned in [None] * 40 + [{"ghostlight-lantern"}] * 40]
    assert set(rolls[:40]) == {"ghostlight-lantern", "ghostlight-twin"}
    assert set(rolls[40:]) == {"ghostlight-twin"}  # never the one you have


def test_comms_relay_makes_each_run_count_for_more():
    own("ghostlight-lantern")
    show("crow", "ghostlight-lantern")
    trinket_by_id("ghostlight-lantern").ability = AbilityDef(
        name="x", description="x", effect={"comms_relay": 2})
    expedition = send_team("lost_sector", "crow")
    assert expedition.speedup == 2
    run = [expedition.sent_at + timedelta(minutes=10)]
    back, counted = returns_at(expedition, run)
    assert (expedition.base_returns_at - back, counted) == (timedelta(minutes=40), 1)
    # max_speedup still caps it: half of the 2-hour trip
    runs = run * 3
    assert expedition.base_returns_at - returns_at(expedition, runs)[0] == timedelta(hours=1)
    expedition.speedup = None
    assert expedition.base_returns_at - returns_at(expedition, run)[0] == timedelta(minutes=20)


def test_an_echo_repeats_the_strongest_other_trinket():
    horn, shard = carried(success=0.08), carried("engram", faster=0.2)
    rare = carried(success=0.03, rarity="rare")
    glyph = carried("chicken", echo=True)
    boosts = combine([rare, horn, shard, glyph])
    # The rarest, closest to the top of its range: the +8% exotic, counted twice
    assert boosts.success == pytest.approx(0.19)
    assert boosts.echo == ("chicken", glyph.trinket.id, horn.trinket.id)
    loot = carried(loot_chance=1.3)
    assert combine([loot, glyph]).loot_chance == pytest.approx(1.69)
    # Nothing it can repeat: on its own, or with only best-one-counts effects
    assert combine([glyph]).echo is None
    assert combine([glyph, carried(salvage=1.0)]).echo is None


def test_an_echo_on_the_send_screen_and_in_the_report():
    own("ghostlight-lantern")
    own("paracausal-shard")
    show("crow", "ghostlight-lantern")
    trinket_by_id("ghostlight-lantern").ability = AbilityDef(
        name="Echo", description="x", effect={"echo": True})
    with session_scope() as db:
        [alone] = preview_trinkets(db, slot_of("dungeon"), ["crow"], NOW)["trinkets"]
    assert not alone["active"] and alone["ability"]["condition"] == "With another trinket"

    show("engram", "paracausal-shard")
    with session_scope() as db:
        view = preview_trinkets(db, slot_of("dungeon"), ["crow", "engram"], NOW)
    echo = next(t for t in view["trinkets"] if t["trinket_id"] == "ghostlight-lantern")
    assert echo["active"] and echo["value_label"] == "Echoes Paracausal Shard"
    assert view["hours"] == pytest.approx(12 * 0.75 * 0.75, abs=0.01)  # the shard, twice
    expedition = send_team("dungeon", "crow", "engram")
    assert any("Ghostlight Lantern" in line and "Paracausal Shard" in line
               for line in expedition.report)


def test_rewind_gives_a_failed_roll_a_second_try(monkeypatch):
    own("ghostlight-lantern")
    show("crow", "ghostlight-lantern")
    lantern = trinket_by_id("ghostlight-lantern")
    with session_scope() as db:
        plain = dict(success_parts_for(db, ["crow"]))
    lantern.ability = AbilityDef(name="Rewind", description="x", effect={"second_chance": 0.4})
    with session_scope() as db:
        parts = dict(success_parts_for(db, ["crow"]))
        p = sum(plain.values()) - plain.get("trinkets", 0)  # without the lantern's old +3%
        assert parts["rewind"] == pytest.approx((1 - p) * p * 0.4, abs=1e-4)
        assert preview(db, slot_of("dungeon"), ["crow"], NOW) == pytest.approx(
            p + parts["rewind"], abs=1e-4)
    # The cap holds: nothing to add once the odds are at it
    rules = get_expedition_rules()
    assert dict(success_parts(rules.type_for("dungeon"), [companion("crow")], [bond_at(10)],
                              boosts=Boosts(success=1, second_chance=0.4))).get("rewind") is None

    # A roll that misses the first chance but lands in the rewind slice is a clear, and
    # the report says the rewind did it
    first = p + parts["rewind"] / 2
    monkeypatch.setattr("lightlings.core.expeditions.random.Random",
                        lambda seed=None: FirstRoll(first))
    expedition = send_team("dungeon", "crow")
    assert expedition.success
    assert any("Ghostlight Lantern" in line and ("over" in line or "flipped" in line
               or "backwards" in line) for line in expedition.report)


def test_friendship_counts_shared_trips_and_raises_the_odds():
    with session_scope() as db:
        strangers = preview(db, slot_of("dungeon"), ["crow", "engram"], NOW)
    past_trip("crow", "engram")
    past_trip("engram", "crow", success=False)  # order doesn't matter, wipes count
    past_trip("crow", "engram", "chicken")      # three pairs from one trip
    past_trip("crow", "engram", collected=False)  # not read yet - doesn't count
    with session_scope() as db:
        trips = shared_trips(db, NOW)
        assert preview(db, slot_of("dungeon"), ["crow", "engram"], NOW) == pytest.approx(
            strangers + 0.02)
        [pair] = preview_friends(db, ["crow", "engram"], NOW)
        listed = expeditions_view(db, NOW)["friendships"]
    assert trips[pair_of("crow", "engram")] == 3
    assert trips[pair_of("chicken", "crow")] == trips[pair_of("chicken", "engram")] == 1
    assert pair == {
        "companion_ids": ["crow", "engram"], "trips": 3, "tier": "Squadmates",
        "tier_rank": 1, "tier_count": 3, "bonus": 0.02, "next_tier": "Friends", "next_at": 8,
        "counts": True,
    }
    assert listed[0]["companion_ids"] == ["crow", "engram"]  # closest first
    best, second = friends_of("crow", trips)
    assert (best["companion_id"], best["trips"], second["companion_id"]) == ("engram", 3, "chicken")
    assert friends_of("engram", trips)[0]["companion_id"] == "crow"
    assert [friend_tier(n) and friend_tier(n).name for n in (2, 3, 14, 40)] == [
        None, "Squadmates", "Friends", "Inseparable"]


def test_friendship_lines_in_reports(monkeypatch):
    friendship = get_expedition_rules().friendship
    every_friend_line = {line for t in friendship.tiers for line in t.lines} | {
        line for p in friendship.pairs for line in p.lines}
    strangers = send_team("dungeon", "crow", "engram")
    assert not every_friend_line & set(strangers.report)
    assert not any("{" in line for line in strangers.report)

    # Two trips before, collecting this third one crosses into Squadmates
    past_trip("crow", "engram", days_ago=2)
    past_trip("crow", "engram", days_ago=1)
    with session_scope() as db:
        before = shared_trips(db)
        collect(db, strangers.id, NOW + timedelta(hours=13))
        after = shared_trips(db)
        reopen_board(db, NOW)
    [up] = friendship_ups(["crow", "engram"], before, after)
    assert (up["tier"], up["trips"]) == ("Squadmates", 3)
    assert friendship_ups(["crow", "engram"], after, after) == []

    # Now friends: their own duo lines, {a}/{b} in the pair's order...
    later = NOW + timedelta(hours=14)  # still today's board
    duo = next(p for p in friendship.pairs if p.key == pair_of("crow", "engram"))
    report = send_team("dungeon", "engram", "crow", now=later).report
    assert {line.format(a="Crow", b="Engram") for line in duo.lines} & set(report)
    # ...or, without duo lines, their tier's lines in the order you picked them
    monkeypatch.setattr(friendship, "pairs", [])
    with session_scope() as db:
        db.query(Expedition).filter(Expedition.collected_at.is_(None)).delete()
        reopen_board(db, NOW)
    report = send_team("dungeon", "engram", "crow", now=later).report
    assert {line.format(a="Engram", b="Crow") for line in friend_tier(3).lines} & set(report)


def test_api():
    # The API runs on the real clock, so set things up relative to now
    now = utcnow()
    complete("ls-the-rift:expert", when=now - timedelta(days=2))
    for days in range(2, 5):
        past_trip("crow", "engram", days_ago=days, now=now)
    own("ghostlight-lantern")
    show("crow", "ghostlight-lantern")
    from lightlings.web.app import app

    with TestClient(app) as client:
        unlock_everyone()  # startup reloaded the companions
        companions = {c["id"]: c for c in client.get("/api/companions").json()["companions"]}
        [friend] = companions["crow"]["friends"]
        assert (friend["companion_id"], friend["tier"]) == ("engram", "Squadmates")
        lantern = next(t for t in client.get("/api/trinkets").json()["trinkets"]
                       if t["id"] == "ghostlight-lantern")
        assert lantern["ability"]["name"] == "Guiding light"

        board_today = client.get("/api/expeditions").json()
        assert board_today["friendships"][0]["trips"] == 3
        assert all("loot_chance" in o for o in board_today["offers"])
        offer = board_today["offers"][0]
        body = client.post(f"/api/expeditions/{offer['slot']}/preview",
                           json={"companion_ids": ["crow"]}).json()
        assert body["problem"] is None
        assert [t["trinket_id"] for t in body["trinkets"]] == ["ghostlight-lantern"]
        assert body["trinkets"][0]["ability"]["value_label"] == "+3%"
        assert (body["hours"], body["loot_chance"]) == (offer["hours"], offer["loot_chance"])
        duo = next((o for o in board_today["offers"] if o["fireteam"] >= 2), None)
        if duo:  # the board is seeded by today's date, so it may hold only lost sectors
            seen = client.post(f"/api/expeditions/{duo['slot']}/preview",
                               json={"companion_ids": ["crow", "engram"]}).json()
            assert seen["friends"][0]["tier"] == "Squadmates"

        slot = next(o["slot"] for o in board_today["offers"] if o["kind"] == "lost_sector")
        problem = client.post(f"/api/expeditions/{slot}/preview",
                              json={"companion_ids": ["chicken"]}).json()
        assert problem["chance"] is None and "with you" in problem["problem"]
        sent = client.post(f"/api/expeditions/{slot}/send", json={"companion_ids": ["engram"]})
        assert sent.status_code == 200 and sent.json()["status"] == "away"
        assert sent.json()["returns_at"].endswith("Z")
        companions = {c["id"]: c for c in client.get("/api/companions").json()["companions"]}
        assert companions["engram"]["away_until"].endswith("Z")
        assert companions["crow"]["away_until"] is None
        equip = client.put("/api/companions/active", json={"companion_id": "engram"})
        assert equip.status_code == 409 and "expedition" in equip.json()["detail"]
        assert client.post(f"/api/expeditions/{sent.json()['id']}/collect").status_code == 409


# Raids: one a week, in their own slot


def open_raids():
    rules = get_expedition_rules()
    rules.raid.unlock_level = 1
    return rules


def sure_raid():
    # A raid they can't fail
    raid_type = open_raids().raid.type
    raid_type.base_success = 1.0
    raid_type.cap = 1.0


def raid_now(now=NOW):
    with session_scope() as db:
        return expeditions_view(db, now)["raid"]


def send_raid(*companion_ids, now=NOW):
    with session_scope() as db:
        return send(db, RAID_SLOT, list(companion_ids), now)


def test_raids_take_turns_week_by_week():
    week = week_start(NOW)
    picks = [weekly_raid(week + timedelta(weeks=i)).id for i in range(6)]
    assert set(picks) == {r.id for r in get_expedition_rules().raids}
    assert all(a != b for a, b in zip(picks, picks[1:], strict=False))
    assert weekly_raid(week_start(NOW + timedelta(days=2))).id == picks[0]  # same all week


def test_raids_are_locked_until_their_level():
    get_expedition_rules().raid.unlock_level = 99
    view = raid_now()
    assert (view["status"], view["offer"], view["unlock_level"]) == ("locked", None, 99)
    with session_scope() as db, pytest.raises(ExpeditionError, match="unlock at level 99"):
        preview(db, RAID_SLOT, ["crow"], NOW)


def test_the_raid_offer_lists_encounters_with_the_boss_a_secret():
    open_raids()
    raid = weekly_raid(week_start(NOW))
    view = raid_now()
    offer = view["offer"]
    assert (view["status"], offer["slot"], offer["fireteam"]) == ("open", RAID_SLOT, 6)
    assert offer["activity"] == raid.name and offer["last_time"] is None
    names = [e["name"] for e in offer["encounters"]]
    assert names == [e.name for e in raid.encounters[:-1]] + [None]
    # Its favors are the specialties that count this week
    assert offer["specialists"] == [
        c.id for c in get_companions()
        if c.specialty == "any" or set(c.specialty) & set(raid.favors)
    ]
    with session_scope() as db:
        pair = preview(db, RAID_SLOT, ["crow", "engram"], NOW)
    assert offer["best_chance"] >= pair


def test_a_wipe_stops_the_raid_there_and_pays_for_how_far_they_got():
    rules = open_raids()
    rules.raid.type.base_success = 0.0001
    raid = weekly_raid(week_start(NOW))
    for i, encounter in enumerate(raid.encounters):
        encounter.difficulty = 1 if i == 2 else 1e-12  # wipe at the third
    expedition = send_raid("crow", "engram")

    progress = expedition.raid
    assert not expedition.success and expedition.loot is None  # raids drop on a clear only
    assert (progress["total"], progress["cleared"]) == (len(raid.encounters), 2)
    assert [e["result"] for e in progress["encounters"]] == ["cleared", "cleared", "wiped"]
    assert [bool(e["line"]) for e in progress["encounters"]] == [False, False, True]
    assert "{" not in progress["encounters"][-1]["line"]
    share = rules.raid.type.failure_bond + 2 * rules.raid.bond_per_encounter
    assert expedition.bond_xp == round(rules.raid.type.rewards.bond * share)


def test_raid_lines_can_name_two_different_companions():
    rules = open_raids()
    rules.raid.type.base_success = 0.0001
    raid = weekly_raid(week_start(NOW))
    for i, encounter in enumerate(raid.encounters):
        encounter.difficulty = 1 if i == 0 else 1e-12
    raid.encounters[0].wiped = ["{companion}|{other}"]
    a, b = send_raid("crow", "engram").raid["encounters"][0]["line"].split("|")
    assert a != b


def test_a_solo_raid_skips_lines_that_need_someone_else():
    rules = open_raids()
    rules.raid.type.base_success = 0.0001
    rules.raid.wiped = ["{companion} and {other}", "just {companion}"]
    raid = weekly_raid(week_start(NOW))
    for i, encounter in enumerate(raid.encounters):
        encounter.difficulty = 1 if i == 0 else 1e-12
    raid.encounters[0].wiped = ["{companion} waited for {other}"]
    line = send_raid("crow").raid["encounters"][0]["line"]
    assert line.startswith("just ")


def test_a_cleared_raid_is_secret_until_back_and_once_a_week():
    sure_raid()
    raid = weekly_raid(week_start(NOW))
    expedition = send_raid("crow")
    assert expedition.success and expedition.bond_xp == 480
    assert expedition.raid["cleared"] == expedition.raid["total"] == len(raid.encounters)
    assert expedition.base_returns_at == NOW + timedelta(hours=24)
    with session_scope() as db:
        [away] = expeditions_view(db, NOW)["expeditions"]
        back = expeditions_view(db, NOW + timedelta(hours=25))
    assert away["raid"] is None and away["activity"] == raid.name
    assert back["expeditions"][0]["raid"]["cleared"] == len(raid.encounters)
    assert (back["raid"]["status"], back["raid"]["result"]) == ("sent", "cleared")
    assert back["raid"]["cleared"] == len(raid.encounters)
    assert back["raid"]["expedition_id"] == expedition.id
    with pytest.raises(ExpeditionError, match="already been sent"):
        send_raid("engram")
    # The daily board is separate
    assert send_team("lost_sector", "engram").kind == "lost_sector"


def test_reaching_the_boss_reveals_it_and_reset_board_reopens_the_raid():
    sure_raid()
    raid = weekly_raid(week_start(NOW))
    later = NOW + timedelta(hours=25)
    expedition = send_raid("crow")
    with session_scope() as db:
        collect(db, expedition.id, later)
        assert reopen_board(db, later) == 1
    view = raid_now(later)
    assert view["status"] == "open"
    assert view["offer"]["encounters"][-1]["name"] == raid.encounters[-1].name
    total = len(raid.encounters)
    assert view["offer"]["last_time"] == {"cleared": total, "total": total, "wiped_at": None,
                                         "wiped_attempts": None}


def test_bad_raids_are_refused():
    shipped = get_expedition_rules().model_dump()

    def refused(change, problem):
        data = copy.deepcopy(shipped)
        change(data)
        with pytest.raises(ValidationError, match=problem):
            ExpeditionRules.model_validate(data)

    refused(lambda d: d.update(raid=None), "raids need")
    refused(lambda d: d["types"].append(d["raid"]["type"]), "can't be in types too")
    refused(lambda d: d["raids"].append(d["raids"][0]), "only appear once")
    refused(lambda d: d["raids"][0]["encounters"][0]["cleared"].append("{companoin}!"),
            "companoin")
    refused(lambda d: d["raid"].update(wiped=["{companion} lost {other}"]), "without {other}")
    refused(lambda d: d["raids"][0].update(encounters=[]), "at least one encounter")
    refused(lambda d: d["raids"][0]["encounters"][0].update(cleared=["hi"]), "never show")


def test_raid_api():
    from lightlings.web.app import app

    with TestClient(app) as client:
        unlock_everyone()  # startup reloaded the content
        sure_raid()
        raid = client.get("/api/expeditions").json()["raid"]
        assert raid["status"] == "open" and raid["offer"]["encounters"][-1]["name"] is None
        assert raid["offer"]["fireteam_bonus"] == [0, 0.03, 0.08, 0.18, 0.35, 0.60]
        odds = client.post(f"/api/expeditions/{RAID_SLOT}/preview",
                           json={"companion_ids": ["crow", "engram"]}).json()
        assert odds["chance"] == 1.0
        fireteam = next(p for p in odds["breakdown"] if p["kind"] == "fireteam")
        assert fireteam["avg_bond"] >= 1
        sent = client.post(f"/api/expeditions/{RAID_SLOT}/send",
                           json={"companion_ids": ["crow", "engram"]})
        assert sent.status_code == 200 and sent.json()["raid"] is None  # secret while away
        again = client.post(f"/api/expeditions/{RAID_SLOT}/send", json={"companion_ids": ["moth"]})
        assert again.status_code == 409

        # Bring them home, and the report has every encounter
        with session_scope() as db:
            expedition = db.get(Expedition, sent.json()["id"])
            expedition.sent_at -= timedelta(days=2)
            expedition.base_returns_at -= timedelta(days=2)
        board_now = client.get("/api/expeditions").json()
        assert board_now["raid"]["result"] == "cleared"
        [back] = board_now["expeditions"]
        assert back["raid"]["cleared"] == back["raid"]["total"]
        assert client.get("/api/celebrations").json()["bond_ups"] == []  # starts the markers
        collected = client.post(f"/api/expeditions/{back['id']}/collect").json()
        assert collected["expedition"]["raid"]["encounters"][-1]["line"]
        # 480 Bond levels both up; the report shows it, so no popup follows
        ups = {u["companion_id"]: u for u in collected["bond_ups"]}
        assert set(ups) == {"crow", "engram"}
        assert all(u["to_level"] == collected["bond_after"][cid]["level"] > u["from_level"]
                   for cid, u in ups.items())
        assert client.get("/api/celebrations").json()["bond_ups"] == []
