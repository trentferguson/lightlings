from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from lightlings.core import bond as bond_module
from lightlings.core import wishes
from lightlings.core.bond import (
    EquipTimeline,
    PrestigeError,
    bond_for_xp,
    bond_xp_by_companion,
    bonds,
    load_bond_rules,
    max_bond_cost,
    prestige,
    run_awards,
)
from lightlings.core.bounties import (
    BountyClaimError,
    bounty_views,
    claim_bounty,
    load_bounties,
    week_start,
    weekly_bounties,
)
from lightlings.core.celebrations import acknowledge, pending
from lightlings.core.companion_state import variant_views
from lightlings.core.companions import get_companions, load_companions
from lightlings.core.config import AppConfig
from lightlings.core.db import (
    ActivityRun,
    BountyClaim,
    BungieAccount,
    Character,
    CompanionEquip,
    Expedition,
    ManualCheck,
    WishClaim,
    session_scope,
    utcnow,
)
from lightlings.core.expeditions import board, has_specialty, load_expeditions, preview
from lightlings.core.matcher import run_matcher
from lightlings.core.traits import TraitDef
from lightlings.core.trinkets import DisplayError, display_for, set_display
from lightlings.core.wishes import (
    WishClaimError,
    WishPool,
    claim_wish,
    day_start,
    load_wishes,
    parse_wish_text,
    plain_wish_text,
    wish_view,
)

from .conftest import REPO_CONTENT_DIR, link_account, load_shipped_content

# Tuesday Nov 10 2026, 17:00 UTC is a weekly reset
RESET = datetime(2026, 11, 10, 17, 0)
DURING = RESET + timedelta(days=2)
TRACKING_STARTED = RESET - timedelta(days=30)
MAX = 10

LOST_SECTOR_MODE = 87
DUNGEON_MODE = 82
WQ_ARRIVAL_LEGENDARY = 1136614837  # catalog: wq-the-arrival:legendary


@pytest.fixture(autouse=True)
def setup():
    load_shipped_content()
    # Traits off: tests give companions the ones they're about
    for companion in get_companions():
        companion.traits = []
    link_account(tracking_started_at=TRACKING_STARTED)
    yield
    load_expeditions(REPO_CONTENT_DIR / "expeditions" / "expeditions.yaml")


def run(instance_id, when, *, mode=LOST_SECTOR_MODE, activity_hash=1, completed=True, deaths=0,
        players=1, start=0, played=600, character_id=111, stats=None):
    # A lost sector run, solo + deathless + from the start unless told otherwise
    with session_scope() as db:
        db.add(ActivityRun(instance_id=instance_id, character_id=character_id, mode=mode,
                           activity_hash=activity_hash, period=when, completed=completed,
                           deaths=deaths, player_count=players, start_seconds=start,
                           time_played_seconds=played, pgcr_stats=stats))


def clear_runs():
    with session_scope() as db:
        db.query(ActivityRun).delete()
        db.query(CompanionEquip).delete()
        db.query(BountyClaim).delete()


def equip(companion_id, when):
    with session_scope() as db:
        db.add(CompanionEquip(companion_id=companion_id, equipped_at=when))


def awards():
    with session_scope() as db:
        return run_awards(db)


def labels(award):
    return [label for label, _ in award.modifiers]


def test_bond_curve_and_prestige_math():
    for xp, level, into, next_cost in [(0, 1, 0, 250), (249, 1, 249, 250), (250, 2, 0, 400),
                                       (650, 3, 0, 550), (7650, 10, 0, None)]:
        bond = bond_for_xp(xp)
        assert (bond.level, bond.xp_into_level, bond.xp_for_next_level) == (level, into, next_cost)

    climb = max_bond_cost()
    assert climb == 7650  # 250 + 400 + ... + 1450 with the shipped curve
    assert bond_for_xp(climb + 300).level == MAX  # no prestige: still capped at max
    after = bond_for_xp(climb + 300, prestige=1)
    assert (after.level, after.xp_into_level, after.xp_for_next_level) == (2, 50, 400)
    assert after.best_level == MAX and after.total_xp == climb + 300


def test_run_bonuses_and_their_stable_tags():
    run(1, DURING)
    run(2, DURING + timedelta(hours=1), players=3, deaths=1, start=240, played=300)
    solo, joined = awards()
    # 20 base x solo 1.5 x deathless 1.25 x first this week 1.25
    assert labels(solo) == ["Solo", "Deathless", "First this week"]
    assert solo.xp == round(20 * 1.5 * 1.25 * 1.25)
    assert solo.companion_id == "chicken"
    # The app keys companion chatter off tags, not the display labels
    assert solo.tags == ["solo", "deathless", "first_this_week"]
    assert joined.modifiers == [("Joined midway", 0.5)] and joined.xp == 10
    assert joined.tags == ["joined_midway"]


def test_personal_bests_count_runs_from_before_tracking():
    # Earns nothing, but sets the time to beat
    run(0, TRACKING_STARTED - timedelta(days=1), players=3, deaths=2, played=500)
    run(1, DURING, players=3, deaths=2, played=600)
    run(2, DURING + timedelta(hours=1), players=3, deaths=2, played=700)
    run(3, DURING + timedelta(hours=2), players=3, deaths=2, played=450)
    first, slower, faster = awards()
    assert [first.instance_id, slower.instance_id, faster.instance_id] == [1, 2, 3]
    assert labels(first) == ["First this week"]
    assert slower.modifiers == [] and slower.xp == 20
    assert labels(faster) == ["Personal best"]


def test_fresh_mode_personal_bests_start_at_tracking():
    with session_scope() as db:
        db.get(BungieAccount, 1).history_mode = "fresh"
    run(0, TRACKING_STARTED - timedelta(days=1), players=3, deaths=2, played=500)
    run(1, DURING, players=3, deaths=2, played=600)
    run(2, DURING + timedelta(hours=1), players=3, deaths=2, played=550)
    first, faster = awards()
    assert labels(first) == ["First this week"]
    assert labels(faster) == ["Personal best"]


def test_runs_credit_whoever_was_equipped_and_only_tracked_runs_count():
    equip("engram", DURING)
    run(1, DURING - timedelta(hours=1))                       # before any equip -> starter
    run(2, DURING + timedelta(hours=1))                       # engram
    run(2, DURING + timedelta(hours=1), character_id=222)     # same instance, other character
    run(3, DURING, mode=5)                                    # Crucible
    run(4, DURING + timedelta(hours=2), mode=2, activity_hash=WQ_ARRIVAL_LEGENDARY, played=900)
    with session_scope() as db:
        assert EquipTimeline(db).at(RESET) == "chicken"
        db.add(BountyClaim(bounty_id="x", week_start=RESET, companion_id="engram", bond_xp=300))

    found = awards()
    assert [(a.instance_id, a.companion_id, a.category_name) for a in found] == [
        (1, "chicken", "Lost sector"), (2, "engram", "Lost sector"),
        (4, "engram", "Campaign mission (Legendary)"),
    ]
    assert found[2].activity_name == "The Arrival"
    with session_scope() as db:
        assert bond_xp_by_companion(db) == {
            "chicken": 47, "engram": found[1].xp + found[2].xp + 300}


POOL = """
weekly_count: 2
bounties:
  - id: sectors
    name: Sectors
    description: Complete 2 lost sectors.
    count: 2
    bond_xp: 100
    match: { modes: [87] }
  - id: legend
    name: Legend
    description: Clear a Legendary mission without dying.
    count: 1
    bond_xp: 75
    deathless: true
    match: { catalog: [{ kind: mission, variant: legendary }] }
"""


def test_bounties_are_drawn_per_tuesday_week():
    for now, expected in [
        (RESET, RESET),
        (RESET - timedelta(minutes=1), RESET - timedelta(days=7)),
        (RESET + timedelta(days=6, hours=23), RESET),
        (datetime(2026, 11, 9, 12, 0), RESET - timedelta(days=7)),  # Monday -> last Tuesday
    ]:
        assert week_start(now) == expected

    load_bounties(REPO_CONTENT_DIR / "bounties" / "bounties.yaml")
    this_week = [b.id for b in weekly_bounties(RESET)]
    assert len(this_week) == 3
    assert this_week == [b.id for b in weekly_bounties(RESET)]  # same draw every time
    weeks = {tuple(b.id for b in weekly_bounties(RESET + timedelta(days=7 * i))) for i in range(6)}
    assert len(weeks) > 1  # and it actually rotates


def test_bounty_progress_and_claims(tmp_path):
    path = tmp_path / "bounties.yaml"
    path.write_text(POOL, encoding="utf-8")
    load_bounties(path)

    def views():
        with session_scope() as db:
            return {b["id"]: b for b in bounty_views(db, now=DURING)["bounties"]}

    with session_scope() as db, pytest.raises(BountyClaimError, match="isn't complete"):
        claim_bounty(db, "sectors", "chicken", now=DURING)
    run(1, DURING)
    run(2, DURING, completed=False)                # not completed
    run(3, RESET - timedelta(hours=1))             # last week
    run(4, DURING)
    run(4, DURING, character_id=222)               # same instance on 2 characters -> once
    run(10, DURING, mode=2, activity_hash=WQ_ARRIVAL_LEGENDARY, deaths=3)
    sectors = views()["sectors"]
    assert (sectors["progress"], sectors["complete"]) == (2, True)
    assert views()["legend"]["progress"] == 0  # needed deathless
    run(11, DURING, mode=2, activity_hash=WQ_ARRIVAL_LEGENDARY)
    assert views()["legend"]["complete"]

    with session_scope() as db:
        claim = claim_bounty(db, "sectors", "chicken", now=DURING)
        assert (claim.companion_id, claim.bond_xp) == ("chicken", 100)
    with session_scope() as db, pytest.raises(BountyClaimError, match="Already claimed"):
        claim_bounty(db, "sectors", "chicken", now=DURING)
    with session_scope() as db, pytest.raises(BountyClaimError, match="this week's"):
        claim_bounty(db, "not-a-bounty", "chicken", now=DURING)
    assert views()["sectors"]["claimed"]


def trait(**fields) -> TraitDef:
    base = {"id": "test", "name": "Test trait", "description": "", "hook": "run",
            "effect": {"bond_multiplier": 1.2}}
    return TraitDef(**{**base, **fields})


def give(companion_id, *traits):
    next(c for c in get_companions() if c.id == companion_id).traits = list(traits)


def kills(total, **kinds):
    # A PGCR kill breakdown: kills(40, precision=20, melee=4)
    return {"kills": total, "precision": 0, "grenade": 0, "melee": 0, "super": 0,
            "ability": 0, **kinds}


def trait_factors():
    # The trait's multiplier on each award, None where no trait applied
    return [a.modifiers[-1][1] if a.trait_id else None for a in awards()]


def test_traits_boost_matching_runs_of_the_equipped_companion():
    give("chicken", trait(when={"category": ["lost-sector"]}))
    run(1, DURING, players=3, deaths=1)
    [award] = awards()
    assert award.modifiers[-1] == ("Test trait", 1.2)
    assert award.tags == ["first_this_week", "perk"]  # "perk" is what the app knows traits by
    assert award.trait_id == "test" and award.xp == round(20 * 1.25 * 1.2)

    clear_runs()
    give("chicken", trait(when={"solo": True, "deathless": True}))
    run(1, DURING)
    run(2, DURING + timedelta(hours=1), deaths=2)  # solo, but died: every condition must hold
    assert trait_factors() == [1.2, None]

    clear_runs()
    give("chicken")
    give("engram", trait(when={"category": ["dungeon"]}))
    run(1, DURING, mode=DUNGEON_MODE)                    # chicken equipped - not its trait
    equip("engram", DURING + timedelta(minutes=30))
    run(2, DURING + timedelta(hours=1))                  # engram, but not a dungeon
    run(3, DURING + timedelta(hours=2), mode=DUNGEON_MODE, activity_hash=2)
    assert [a.trait_id for a in awards()] == [None, None, "test"]

    clear_runs()
    give("chicken", trait(id="small", name="Small", when={"solo": True}),
         trait(id="big", name="Big", when={"deathless": True}, effect={"bond_multiplier": 1.25}))
    run(1, DURING)
    [award] = awards()
    assert award.trait_id == "big" and "Small" not in labels(award)  # only the strongest
    assert award.tags.count("perk") == 1


def test_traits_that_read_history():
    gated = trait(when={"solo": True}, min_bond=5)
    assert not gated.unlocked(best_level=4, prestiges=0)
    assert gated.unlocked(best_level=5, prestiges=0)
    after_prestige = trait(when={"solo": True}, prestige=1)
    assert not after_prestige.unlocked(best_level=10, prestiges=0)
    assert after_prestige.unlocked(best_level=10, prestiges=1)

    # Bond-gated: only boosts runs after it unlocked (a bounty passes Bond 2 between runs)
    give("chicken", trait(when={"solo": True}, min_bond=2))
    run(1, DURING)
    with session_scope() as db:
        db.add(BountyClaim(bounty_id="x", week_start=RESET, companion_id="chicken", bond_xp=300,
                           claimed_at=DURING + timedelta(minutes=30)))
    run(2, DURING + timedelta(hours=1))
    assert trait_factors() == [None, 1.2]

    clear_runs()
    give("chicken", trait(when={"deathless": True}, effect={"bond_multiplier": 1.05},
                          stacks={"per": "deathless_streak", "max": 1.12}))
    for i in range(3):
        run(i + 1, DURING + timedelta(hours=i))
    run(4, DURING + timedelta(hours=3), deaths=1)        # the streak ends
    run(5, DURING + timedelta(hours=4))
    assert trait_factors() == [1.05, 1.1, 1.12, None, 1.05]

    clear_runs()
    give("chicken", trait(when={"after_wipe": True}))
    run(1, DURING, completed=False, deaths=4)            # a wipe: no Bond, but an attempt
    run(2, DURING + timedelta(hours=1))
    run(3, DURING + timedelta(hours=2))                  # nothing failed since the clear
    assert [a.instance_id for a in awards()] == [2, 3]
    assert trait_factors() == [1.2, None]

    clear_runs()
    give("chicken", trait(when={"attempt": 3}))
    run(1, DURING, completed=False)
    run(2, DURING + timedelta(minutes=10), completed=False)
    run(3, DURING + timedelta(minutes=20), activity_hash=2)   # a different activity
    run(4, DURING + timedelta(minutes=30))                    # third try at the first
    assert trait_factors() == [None, 1.2]


def test_run_session_and_time_conditions(monkeypatch):
    run(1, DURING)
    run(2, DURING + timedelta(hours=1), played=300)
    run(3, DURING + timedelta(hours=2), activity_hash=2, deaths=2, players=2)
    run(4, DURING + timedelta(days=4))                   # a new day, back from a break
    for when, expected in [
        ({"runs_today": 3}, [None, None, 1.2, None]),
        ({"different_activities_today": 2}, [None, None, 1.2, None]),
        ({"same_activity_again": True}, [None, 1.2, None, None]),
        ({"days_away": 3}, [None, None, None, 1.2]),
        ({"max_deaths": 1}, [1.2, 1.2, None, 1.2]),
        ({"under_minutes": 8}, [None, 1.2, None, None]),
        ({"fireteam_size": 2}, [None, None, 1.2, None]),
        ({"activity": ["hash:2"]}, [None, None, 1.2, None]),
    ]:
        give("chicken", trait(when=when))
        assert trait_factors() == expected, when

    # 04:30 UTC on Nov 12 is 10:30pm the night before in Chicago. Explicit UTC first, so a
    # LL_TIMEZONE in the developer's .env can't leak in; an unknown zone falls back to UTC.
    clear_runs()
    run(1, DURING.replace(hour=4, minute=30))
    give("chicken", trait(when={"hour": [22, 4]}))
    monkeypatch.setattr(bond_module, "load_config", lambda: AppConfig(timezone="UTC"))
    assert trait_factors() == [None]
    monkeypatch.setattr(bond_module, "load_config", lambda: AppConfig(timezone="America/Chicago"))
    assert trait_factors() == [1.2]
    give("chicken", trait(when={"hour": [4, 5]}))
    monkeypatch.setattr(bond_module, "load_config", lambda: AppConfig(timezone="Mars/Olympus"))
    assert trait_factors() == [1.2]


def test_playstyle_and_class_conditions():
    run(1, DURING, stats=kills(50, precision=20))
    run(2, DURING + timedelta(hours=1), stats=kills(40, precision=5, melee=10, grenade=6, super=4))
    run(3, DURING + timedelta(hours=2), stats=kills(10, precision=10, melee=10))  # too few kills
    run(4, DURING + timedelta(hours=3), stats=None)                              # no PGCR yet
    run(5, DURING + timedelta(hours=4), stats=kills(0))
    for when, expected in [
        ({"precision_share": 0.4}, [1.2, None, None, None, None]),
        ({"melee_share": 0.25}, [None, 1.2, None, None, None]),
        # grenade + melee + super + ability kills together
        ({"ability_share": 0.5}, [None, 1.2, None, None, None]),
        ({"precision_share": 0.1}, [1.2, 1.2, None, None, None]),
    ]:
        give("chicken", trait(when=when))
        assert trait_factors() == expected, when

    clear_runs()
    give("chicken", trait(when={"class": ["warlock", "Hunter"]}))
    with session_scope() as db:
        db.add_all([Character(character_id=1, class_type=0),    # Titan
                    Character(character_id=2, class_type=2),    # Warlock
                    Character(character_id=3, class_type=1)])   # Hunter
    for i in range(1, 5):                                      # 4 = an unknown character
        run(i, DURING + timedelta(hours=i), character_id=i)
    assert trait_factors() == [None, 1.2, 1.2, None]


def test_bad_traits_are_rejected():
    for fields, problem in [
        ({"hook": "lunch", "when": {"solo": True}}, "unknown hook"),
        ({"when": {"sollo": True}}, "unknown condition 'sollo'"),
        ({"icon": "teapot"}, "unknown icon 'teapot'"),
        ({"when": {"solo": "yes"}}, "condition 'solo' expects true or false"),
        ({"when": {"hour": [22]}}, r"condition 'hour' expects \[start, end\]"),
        ({"when": {"weekday": ["funday"]}}, "unknown days"),
        ({"when": {"precision_share": 40}}, "expects a fraction of kills"),
        ({"when": {"melee_share": 0}}, "expects a fraction of kills"),
        ({"when": {"class": ["gunslinger"]}}, "unknown classes"),
        ({}, "needs at least one condition"),
        ({"when": {"solo": True}, "effect": {"bond_multiplier": 0.8}}, "above 1"),
        ({"when": {"solo": True}, "effect": {"success": 0.05}}, "isn't a run effect"),
        ({"when": {"solo": True}, "effect": {}}, "exactly one effect"),
        ({"when": {"solo": True}, "stacks": {"per": "vibes", "max": 1.3}}, "isn't a count"),
        ({"when": {"solo": True}, "stacks": {"per": "attempt", "max": 1.1}}, "stacks.max"),
    ]:
        with pytest.raises(ValidationError, match=problem):
            trait(**fields)

    assert trait(when={"solo": True}).value_label() == "×1.2"
    growing = trait(when={"solo": True}, effect={"bond_multiplier": 1.05},
                    stacks={"per": "deathless_streak", "max": 1.25})
    assert growing.value_label() == "up to ×1.25"


def test_shipped_companions_traits_and_specialties():
    companions = {c.id: c for c in load_companions(REPO_CONTENT_DIR / "companions")}
    categories = {c.id for c in load_bond_rules(REPO_CONTENT_DIR / "bond" / "bond.yaml").categories}
    assert companions
    for companion in companions.values():
        assert companion.traits, f"{companion.id} has no traits"
        signature = companion.traits[0]
        assert signature.loves and signature.min_bond == 1, f"{companion.id}'s first trait"
        assert companion.loves == signature.loves
        assert signature.icon, f"{companion.id}'s signature trait needs an icon"
        assert all(set(t.categories()) <= categories for t in companion.traits)
        if companion.specialty != "any":
            assert set(companion.specialty) <= categories
        # Every trait needs something to say when it fires: its own lines or the shared pool
        assert companion.lines.get("perk") or all(t.lines for t in companion.traits), (
            f"{companion.id} needs perk lines, or lines on every trait"
        )

    # Specialty is its own field, not derived from traits
    types = {t.kind: t for t in load_expeditions(
        REPO_CONTENT_DIR / "expeditions" / "expeditions.yaml").types}
    crow = companions["crow"]
    assert has_specialty(crow, types["dungeon"]) and not has_specialty(crow, types["mission"])
    assert has_specialty(companions["chicken"], types["mission"])  # "any"
    crow.traits, crow.specialty = [], []
    assert not has_specialty(crow, types["dungeon"])


# Wednesday Nov 11 2026, 17:00 UTC is a daily reset
DAY = datetime(2026, 11, 11, 17, 0)

# Two wishes, so the "never the same twice in a row" rule makes the chain alternate
TEST_POOL = WishPool.model_validate({
    "wishes": [
        {"id": "sector", "text": "I wish for a lost sector!", "bond_xp": 40,
         "match": {"modes": [LOST_SECTOR_MODE]}},
        {"id": "clean-sector", "text": "I wish for a clean lost sector!", "bond_xp": 50,
         "deathless": True, "match": {"modes": [LOST_SECTOR_MODE]}},
    ]
})


@pytest.fixture
def wish_pool(monkeypatch):
    monkeypatch.setattr(wishes, "_pool", TEST_POOL)


def wish_state(now):
    with session_scope() as db:
        return wish_view(db, now=now)


def grant(now):
    with session_scope() as db:
        return claim_wish(db, "chicken", now=now).bond_xp


def test_wishes_chain_up_to_the_daily_limit(wish_pool):
    assert day_start(DAY + timedelta(hours=3)) == DAY == day_start(DAY)
    assert day_start(DAY - timedelta(minutes=1)) == DAY - timedelta(days=1)

    now = DAY + timedelta(hours=1)
    seen, earned = [], 0
    for i in range(TEST_POOL.daily_limit):
        state = wish_state(now)
        assert state["granted_today"] == i
        seen.append(state["wish"]["id"])
        run(100 + i, now)  # a fresh run that finishes after the wish was made
        now += timedelta(minutes=20)
        xp = grant(now)
        assert xp == state["wish"]["bond_xp"]
        earned += xp
    assert all(a != b for a, b in zip(seen, seen[1:], strict=False))

    state = wish_state(now)
    assert (state["granted_today"], state["daily_limit"], state["wish"]) == (7, 7, None)
    run(200, now)
    with pytest.raises(WishClaimError, match="every wish for today"):
        grant(now + timedelta(minutes=20))
    with session_scope() as db:
        assert bond_xp_by_companion(db)["chicken"] >= earned

    tomorrow = wish_state(DAY + timedelta(days=1, minutes=1))
    assert tomorrow["granted_today"] == 0 and tomorrow["wish"] is not None


def test_only_runs_finished_after_the_wish_was_made_count(wish_pool):
    now = DAY + timedelta(hours=2)
    # Two runs before the first wish is granted: the first wish counts both...
    run(1, DAY + timedelta(minutes=10))
    run(2, DAY + timedelta(minutes=30))
    assert wish_state(now)["wish"]["complete"]
    grant(now)
    # ...but neither carries over to the next wish, made at the moment of granting
    nxt = wish_state(now + timedelta(minutes=1))["wish"]
    assert (nxt["progress"], nxt["complete"]) == (0, False)
    with pytest.raises(WishClaimError, match="hasn't come true"):
        grant(now + timedelta(minutes=1))
    # Started 5 minutes before the grant, finished 5 minutes after: counts
    run(3, now - timedelta(minutes=5), played=600)
    assert wish_state(now + timedelta(minutes=10))["wish"]["progress"] == 1


def test_deathless_wish_ignores_runs_with_deaths(wish_pool):
    now = DAY + timedelta(hours=1)
    run(1, DAY + timedelta(minutes=5))
    grant(now)  # which is next depends on the seeded pick
    while wish_state(now)["wish"]["id"] != "clean-sector":
        run(int(now.timestamp()), now)
        now += timedelta(minutes=20)
        grant(now)
    run(999, now, deaths=2)
    assert wish_state(now + timedelta(minutes=15))["wish"]["progress"] == 0
    run(1000, now + timedelta(minutes=15))
    assert wish_state(now + timedelta(minutes=30))["wish"]["complete"]


def test_wish_text_markup():
    lead, parts = parse_wish_text("I wish we could | run a [Solo Op] together.")
    assert lead == "I wish we could"
    assert parts == [
        {"text": "run a ", "highlight": False},
        {"text": "Solo Op", "highlight": True},
        {"text": " together.", "highlight": False},
    ]
    assert plain_wish_text(lead, parts) == "I wish we could run a Solo Op together."
    plain = "Can we go somewhere dark today?"
    assert parse_wish_text(plain) == (None, [{"text": plain, "highlight": False}])

    for text in ["I wish we could | run a [Solo Op together.",
                 "I wish we could | run a Solo Op] together.",
                 "I wish | we could | run a Solo Op.",
                 "I wish we could |"]:
        with pytest.raises(ValueError):
            WishPool.model_validate({"wishes": [
                {"id": "bad", "text": text, "bond_xp": 10, "match": {"modes": [LOST_SECTOR_MODE]}},
            ]})

    pool = load_wishes(REPO_CONTENT_DIR / "wishes" / "wishes.yaml")
    assert pool is not None and len(pool.wishes) >= 5 and pool.daily_limit == 7
    for wish in pool.wishes:  # every shipped wish highlights what it's asking for
        assert any(p["highlight"] for p in parse_wish_text(wish.text)[1]), wish.id


def test_wish_api():
    from lightlings.web.app import app

    with TestClient(app) as client:
        wishes._pool = TEST_POOL  # the app's startup loaded the real pool
        state = client.get("/api/wish").json()
        assert state["wish"]["text"].startswith("I wish")
        # Plain text for the bubble, split for the card
        assert state["wish"]["lead"] is None
        assert "".join(p["text"] for p in state["wish"]["parts"]) == state["wish"]["text"]
        assert client.post("/api/wish/grant").status_code == 409  # not done yet

        run(1, utcnow() - timedelta(minutes=1), played=30)
        body = client.post("/api/wish/grant").json()
        assert body["companion_id"] == "chicken"
        assert body["bond_after"]["total_xp"] - body["bond_before"]["total_xp"] == body["bond_xp"]
        assert body["next"]["granted_today"] == state["granted_today"] + 1


_gifts = iter(range(10_000))


def give_bond(companion_id, xp):
    # Bond is derived from claims; a granted wish is the simplest one to fake
    with session_scope() as db:
        db.add(WishClaim(day_start=datetime(2000, 1, 1) + timedelta(days=next(_gifts)),
                         index=0, wish_id="gift", companion_id=companion_id, bond_xp=xp))


def bond_of(companion_id):
    with session_scope() as db:
        return bonds(db)[companion_id]


def test_prestige():
    now = datetime(2026, 11, 12, 20, 0)
    with session_scope() as db:
        db.add(ManualCheck(goal_id="duality:clear", checked_at=now - timedelta(days=3)))
        db.add(Expedition(
            day_start=datetime(2001, 1, 1), slot=0, content_id="duality", kind="dungeon",
            companion_ids=[], sent_at=datetime(2001, 1, 1), base_returns_at=datetime(2001, 1, 1),
            chance=1, success=True, bond_xp=0, report=[], collected_at=datetime(2001, 1, 1),
            loot={"trinket_id": "tower-token", "rarity": "common", "finder": "engram"},
        ))
        pending(db)  # first look: current levels count as seen
    run_matcher()
    with session_scope() as db:
        dungeon = next(o.slot for o in board(db, day_start(now)) if o.type.kind == "dungeon")
    owned = {"tower-token"}
    with pytest.raises(DisplayError, match="haven't found"):
        set_display("crow", {"right": "paracausal-shard"}, bond_of("crow"), owned)
    with pytest.raises(DisplayError, match="prestiged"):
        set_display("crow", {"left": "tower-token"}, bond_of("crow"), owned)

    give_bond("crow", max_bond_cost() - 1)
    with session_scope() as db, pytest.raises(PrestigeError, match="max Bond"):
        prestige(db, "crow")
    give_bond("crow", 1)
    with session_scope() as db:
        [up] = pending(db)["bond_ups"]
        assert up["to_level"] == MAX and up["variants_unlocked"]
        acknowledge(db, goal_ids=[], level=None, bond_levels={"crow": MAX}, bounty_ids=[],
                    week_start=None)
        chance_before = preview(db, dungeon, ["crow"], now)
        after = prestige(db, "crow")
        assert pending(db)["bond_ups"] == []  # back to 1 isn't a level-up
    assert (after.level, after.prestige, after.best_level) == (1, 1, MAX)

    # Bond skins, expedition strength and the second display spot come with it; the
    # prestige's own skins wait for the climb back up (Bond 5 again)
    crow = next(c for c in get_companions() if c.id == "crow")
    views = {v["id"]: v for v in variant_views(crow, bond_of("crow"), ())}
    assert all(v["unlocked"] for v in views.values() if not v["prestige"])
    later = [v for v in views.values() if v["prestige"] and v["bond_level"] > 1]
    assert later and not any(v["unlocked"] for v in later)
    with session_scope() as db:
        assert preview(db, dungeon, ["crow"], now) == chance_before
    with pytest.raises(DisplayError, match="one spot"):
        set_display("crow", {"right": "tower-token", "left": "tower-token"}, bond_of("crow"), owned)
    set_display("crow", {"left": "tower-token"}, bond_of("crow"), owned)
    assert display_for("crow", bond_of("crow"), owned) == {"right": None, "left": "tower-token"}
    assert display_for("engram", bond_of("engram"), owned) == {"right": None, "left": None}

    # A fresh climb celebrates again, without re-announcing the skins
    give_bond("crow", 250)
    with session_scope() as db:
        [up] = pending(db)["bond_ups"]
    assert (up["from_level"], up["to_level"], up["variants_unlocked"]) == (1, 2, [])
