# The pricing rules in docs/other/balance.md, checked against the shipped content. If
# one fails after you add or change something, the message says what the rule would
# price it at - change the YAML to that, or change the rule (and the doc) on purpose.
import math
from types import SimpleNamespace

from lightlings.core import catalog
from lightlings.core.bond import load_bond_rules
from lightlings.core.bounties import BountyMatch, load_bounties
from lightlings.core.companions import load_companions
from lightlings.core.expeditions import load_expeditions
from lightlings.core.progression import level_for_xp
from lightlings.core.traits import MAX_STACKED_BOND, TraitDef, effect_range
from lightlings.core.trinkets import (
    ABILITY_EFFECTS,
    FLAG_EFFECTS,
    RARITY_FLOOR,
    ability_allowed,
    ability_range,
    load_trinkets,
)
from lightlings.core.wishes import load_wishes

from .conftest import REPO_CONTENT_DIR

# Player XP: size sets the start (small 10, medium 25, large 50); each condition is
# one step up
XP_LADDER = {10, 25, 50, 100, 200, 400}
# Level 50 = everything in the catalog
CATALOG_LEVEL = 50

# Bond. Runs: base_xp = typical minutes x BOND_PER_MINUTE (the minutes are noted next
# to each base_xp in bond.yaml - that part is judgement, so it isn't checked here)
BOND_PER_MINUTE = 2
# Wishes: the base_xp of the run asked for, x1.25 if deathless, x count, to the 5
WISH_DEATHLESS = 1.25
# Bounties: 2.5 x the base_xp of the runs asked for, to the 25
BOUNTY_MULTIPLIER = 2.5
# Expeditions: hours away x 20
EXPEDITION_BOND_PER_HOUR = 20
# A wish or bounty that matches several kinds of content is priced as a run of this
MIXED_BASE_XP = 40


def round_to(value: float, step: int) -> int:
    # Halves round up (2.5 x 90 = 225, not 200)
    return int(math.floor(value / step + 0.5) * step)


def catalog_goals():
    parsed = catalog.parse_catalog(REPO_CONTENT_DIR)
    available = {c["id"] for c in parsed.content if c["available"]}
    for goal in parsed.goals:
        if goal["content_id"] in available:
            yield SimpleNamespace(**goal)


def test_player_xp_follows_the_ladder_and_the_catalog_lands_at_level_50():
    goals = list(catalog_goals())
    off = [f"{g.id} = {g.xp}" for g in goals if g.xp not in XP_LADDER]
    assert not off, f"XP must be one of {sorted(XP_LADDER)} (see balance.md): {off}"
    total = sum(g.xp for g in goals)
    level = level_for_xp(total).level
    assert level == CATALOG_LEVEL, (
        f"100% of the catalog ({total} XP) is level {level} - re-solve BASE_LEVEL_COST in "
        f"progression.py so it's level {CATALOG_LEVEL}"
    )


def base_xp_for(match: BountyMatch, categories) -> int:
    # The first Bond category (same order as runs are matched) that covers everything this
    # match asks for; MIXED_BASE_XP if no single one does
    def key(f):
        return (f.kind, f.variant)

    for category in categories:
        modes_ok = set(match.modes) <= set(category.match.modes)
        catalog_ok = {key(f) for f in match.catalog} <= {key(f) for f in category.match.catalog}
        if modes_ok and catalog_ok:
            return category.base_xp
    return MIXED_BASE_XP


def test_bond_rewards_are_priced_off_play_time():
    categories = load_bond_rules(REPO_CONTENT_DIR / "bond" / "bond.yaml").categories
    for wish in load_wishes(REPO_CONTENT_DIR / "wishes" / "wishes.yaml").wishes:
        base = base_xp_for(wish.match, categories)
        expected = round_to(base * (WISH_DEATHLESS if wish.deathless else 1) * wish.count, 5)
        assert wish.bond_xp == expected, f"wish '{wish.id}' should pay {expected} (base {base})"

    for bounty in load_bounties(REPO_CONTENT_DIR / "bounties" / "bounties.yaml").bounties:
        base = base_xp_for(bounty.match, categories)
        expected = round_to(BOUNTY_MULTIPLIER * base * bounty.count, 25)
        assert bounty.bond_xp == expected, (
            f"bounty '{bounty.id}' should pay {expected} ({bounty.count} x {base} x "
            f"{BOUNTY_MULTIPLIER})"
        )

    rules = load_expeditions(REPO_CONTENT_DIR / "expeditions" / "expeditions.yaml")
    for t in rules.types + ([rules.raid.type] if rules.raid else []):
        expected = round(t.hours * EXPEDITION_BOND_PER_HOUR)
        assert t.rewards.bond == expected, f"{t.kind} expeditions should pay {expected}"


def test_trait_and_trinket_effects_stay_in_range():
    # Each trait effect has an allowed range (EFFECTS in core/traits.py). Only one run trait
    # applies per run, so these bound what any companion adds to a run.
    for companion in load_companions(REPO_CONTENT_DIR / "companions"):
        for trait in companion.traits:
            low, high = effect_range(trait)
            where = f"{companion.id}'s trait '{trait.id}'"
            assert low <= trait.value <= high, (
                f"{where}: {trait.effect_kind} should be between {low} and {high}"
            )
            if trait.stacks:
                assert trait.stacks.max <= MAX_STACKED_BOND, (
                    f"{where}: stacks.max should be at most {MAX_STACKED_BOND}"
                )

    # A trait that only fires once in a while (first run back after 3+ days) may pay up to
    # x2; a shorter break would fire nearly every day, so it keeps the every-run ceiling
    def welcome_back(days: float) -> TraitDef:
        return TraitDef(id="home", name="Home", description="d", hook="run",
                        when={"days_away": days}, effect={"bond_multiplier": 2.0})

    assert effect_range(welcome_back(3)) == (1.1, 2.0)
    assert effect_range(welcome_back(1)) == (1.1, 1.25)

    # Rare and up each have one expedition ability, sized by rarity (ABILITY_EFFECTS,
    # FLAG_EFFECTS and RARITY_FLOOR in core/trinkets.py); lower rarities have none. A
    # conditional one may reach the next rarity's ceiling (CONDITIONAL_CEILING); a
    # stacking one's fully grown `max` must fit the plain range.
    for trinket in load_trinkets(REPO_CONTENT_DIR / "trinkets"):
        if trinket.rarity not in ABILITY_EFFECTS["success"]:
            assert trinket.ability is None, f"{trinket.id}: only rare and up get an ability"
            continue
        ability = trinket.ability
        assert ability is not None, f"{trinket.id}: {trinket.rarity} trinkets need an ability"
        kind = ability.effect_kind
        where = FLAG_EFFECTS.get(kind) or ABILITY_EFFECTS.get(kind) or RARITY_FLOOR
        assert ability_allowed(ability, trinket.rarity), (
            f"{trinket.id}: {trinket.rarity} trinkets can't have {kind}"
            + (f" {ability.value}" if kind == "rarity_floor" else "")
            + f" (allowed at: {', '.join(where)})"
        )
        allowed = ability_range(ability, trinket.rarity)
        if allowed is None:
            continue
        low, high = allowed
        value = ability.stacks.max if ability.stacks else ability.value
        what = "fully grown" if ability.stacks else ("conditional" if ability.when else "")
        assert low <= value <= high, (
            f"{trinket.id}: a {trinket.rarity} {what} {kind} ability "
            f"should be between {low:g} and {high:g}"
        )
        if ability.stacks:
            assert ability.value <= ability.stacks.max, (
                f"{trinket.id}: each step can't be more than stacks.max"
            )
