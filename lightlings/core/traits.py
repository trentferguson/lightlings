from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from pydantic import BaseModel, field_validator, model_validator

# Companion traits: small rules a companion has - "when <hook>, if <conditions>,
# then <effect>". Companions list them under `traits:` in companion.yaml. Hooks,
# conditions and effects come from the fixed menus below, and the loader rejects
# anything else with the valid options listed.
#
# Only the `run` hook exists so far: Bond from runs, in core/bond.py.


# hook -> effect -> allowed range. The loader only checks that the effect exists for
# the hook; tests/test_pricing.py holds shipped content to the ranges.
EFFECTS: dict[str, dict[str, tuple[float, float]]] = {
    "run": {"bond_multiplier": (1.1, 1.25)},
}
# The ceiling for a growing (`stacks`) Bond trait
MAX_STACKED_BOND = 1.3
# The every-run ceiling exists so one companion doesn't make the rest feel wasted. A trait
# that can only fire once in a while may pay more: condition -> (the least value that
# makes it rare, the higher ceiling). days_away 3+ is one run per return from a break.
OCCASIONAL_BOND = {"days_away": (3, 2.0)}


def effect_range(trait: TraitDef) -> tuple[float, float]:
    low, high = EFFECTS[trait.hook][trait.effect_kind]
    if trait.effect_kind == "bond_multiplier" and not trait.stacks:
        for condition, (rare_from, ceiling) in OCCASIONAL_BOND.items():
            value = trait.when.get(condition)
            if value is not None and value >= rare_from:
                high = max(high, ceiling)
    return low, high


WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass
class RunContext:
    # Everything a `run` condition can look at for one completed run. Built in time order
    # by core/bond.py, so the history counters are as of that run.
    category_id: str
    # Content id (e.g. "duality"), or "hash:<n>" if the catalog doesn't name it
    activity: str
    tags: list[str]
    deaths: int
    minutes: float | None
    players: int | None
    # Run start in the player's own time zone (LL_TIMEZONE)
    local_time: datetime
    # Deathless runs in a row, this one included (any deaths reset it, finished or not)
    deathless_streak: int = 0
    # Completed runs since the daily reset (17:00 UTC), this one included
    runs_today: int = 1
    different_activities_today: int = 1
    # The completed run before this one was the same activity
    same_activity_again: bool = False
    # 1 + failed runs of this activity since its last clear
    attempt: int = 1
    # Days since the previous completed run; None if this is the first
    days_away: float | None = None
    # Bungie classType (0 Titan, 1 Hunter, 2 Warlock); None if unknown
    class_type: int | None = None
    # This character's kill breakdown from the PGCR (ActivityRun.pgcr_stats); None until
    # the PGCR is read
    stats: dict[str, int] | None = None

    def share(self, *kinds: str) -> float | None:
        # Fraction of this run's kills of these kinds. None (so no playstyle trait fires)
        # without a PGCR or with too few kills - 3 precision kills of 5 isn't a sharpshooter.
        kills = (self.stats or {}).get("kills") or 0
        if kills < MIN_KILLS_FOR_SHARE:
            return None
        return sum(self.stats.get(k) or 0 for k in kinds) / kills


# Below this many kills, the `*_share` conditions never hold
MIN_KILLS_FOR_SHARE = 20

CLASSES = {"titan": 0, "hunter": 1, "warlock": 2}
ABILITY_KILLS = ("grenade", "melee", "super", "ability")


def _bool(value: Any) -> bool:
    if not isinstance(value, bool):
        raise ValueError("expects true or false")
    return value


def _count(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise ValueError("expects a whole number")
    return value


def _number(value: Any) -> float:
    if not isinstance(value, int | float) or isinstance(value, bool) or value < 0:
        raise ValueError("expects a number")
    return float(value)


def _names(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not value or not all(isinstance(v, str) for v in value):
        raise ValueError("expects a name or a list of names")
    return value


def _hours(value: Any) -> list[int]:
    if (
        not isinstance(value, list) or len(value) != 2
        or not all(isinstance(h, int) and 0 <= h <= 24 for h in value)
    ):
        raise ValueError("expects [start, end] hours, e.g. [22, 4]")
    return value


def _weekdays(value: Any) -> list[str]:
    days = [d.lower()[:3] for d in _names(value)]
    unknown = set(days) - set(WEEKDAYS)
    if unknown:
        raise ValueError(f"unknown days {sorted(unknown)} (use {', '.join(WEEKDAYS)})")
    return days


def _fraction(value: Any) -> float:
    if (
        not isinstance(value, int | float) or isinstance(value, bool)
        or not 0 < value <= 1
    ):
        raise ValueError("expects a fraction of kills, e.g. 0.5 for half")
    return float(value)


def _classes(value: Any) -> list[int]:
    names = [n.lower() for n in _names(value)]
    unknown = set(names) - set(CLASSES)
    if unknown:
        raise ValueError(f"unknown classes {sorted(unknown)} (use {', '.join(CLASSES)})")
    return [CLASSES[n] for n in names]


def _at_least_share(*kinds: str) -> Callable[[RunContext, float], bool]:
    def check(ctx: RunContext, want: float) -> bool:
        share = ctx.share(*kinds)
        return share is not None and share >= want
    return check


def _in_hours(hour: int, window: list[int]) -> bool:
    # [start, end): [22, 4] wraps past midnight
    start, end = window
    return start <= hour < end if start <= end else hour >= start or hour < end


def _has_tag(tag: str) -> Callable[[RunContext, bool], bool]:
    return lambda ctx, want: (tag in ctx.tags) == want


@dataclass(frozen=True)
class Condition:
    parse: Callable[[Any], Any]
    check: Callable[[RunContext, Any], bool]


CONDITIONS: dict[str, Condition] = {
    "category": Condition(_names, lambda ctx, v: ctx.category_id in v),
    "activity": Condition(_names, lambda ctx, v: ctx.activity in v),
    "solo": Condition(_bool, _has_tag("solo")),
    "deathless": Condition(_bool, _has_tag("deathless")),
    "personal_best": Condition(_bool, _has_tag("personal_best")),
    "first_this_week": Condition(_bool, _has_tag("first_this_week")),
    "max_deaths": Condition(_count, lambda ctx, v: ctx.deaths <= v),
    "over_minutes": Condition(_number, lambda ctx, v: ctx.minutes is not None and ctx.minutes > v),
    "under_minutes": Condition(
        _number, lambda ctx, v: ctx.minutes is not None and ctx.minutes < v
    ),
    "fireteam_size": Condition(_count, lambda ctx, v: ctx.players == v),
    "deathless_streak": Condition(_count, lambda ctx, v: ctx.deathless_streak >= v),
    "runs_today": Condition(_count, lambda ctx, v: ctx.runs_today >= v),
    "different_activities_today": Condition(
        _count, lambda ctx, v: ctx.different_activities_today >= v
    ),
    "same_activity_again": Condition(_bool, lambda ctx, v: ctx.same_activity_again == v),
    "after_wipe": Condition(_bool, lambda ctx, v: (ctx.attempt > 1) == v),
    "attempt": Condition(_count, lambda ctx, v: ctx.attempt >= v),
    "hour": Condition(_hours, lambda ctx, v: _in_hours(ctx.local_time.hour, v)),
    "weekday": Condition(_weekdays, lambda ctx, v: WEEKDAYS[ctx.local_time.weekday()] in v),
    "days_away": Condition(
        _number, lambda ctx, v: ctx.days_away is not None and ctx.days_away >= v
    ),
    # Playstyle, from the run's PGCR: at least this share of your kills. Never true with
    # fewer than MIN_KILLS_FOR_SHARE kills.
    "precision_share": Condition(_fraction, _at_least_share("precision")),
    "ability_share": Condition(_fraction, _at_least_share(*ABILITY_KILLS)),
    "melee_share": Condition(_fraction, _at_least_share("melee")),
    "class": Condition(_classes, lambda ctx, v: ctx.class_type in v),
}

# What a growing trait can count (stacks.per)
COUNTS: dict[str, Callable[[RunContext], int]] = {
    "deathless_streak": lambda ctx: ctx.deathless_streak,
    "runs_today": lambda ctx: ctx.runs_today,
    "different_activities_today": lambda ctx: ctx.different_activities_today,
    "attempt": lambda ctx: ctx.attempt,
}


class StacksDef(BaseModel):
    # The effect applies once per count (additively: 1.05 x 3 = x1.15), up to max
    per: str
    max: float

    @field_validator("per")
    @classmethod
    def _known_count(cls, per: str) -> str:
        if per not in COUNTS:
            raise ValueError(f"stacks.per '{per}' isn't a count (use: {', '.join(COUNTS)})")
        return per


# Pixel icons the app can draw for a trait (PIXEL_ICONS in app/src/components/ui/pixel-icon.tsx)
TRAIT_ICONS = {"shield", "skull", "bolt", "flame", "bone", "paw", "lost_sector", "dungeon", "raid"}


class TraitDef(BaseModel):
    # Stable key - never change it once used
    id: str
    name: str
    description: str
    # The signature trait's couple of words for the companion picker
    loves: str | None = None
    # The signature trait's icon on Customize (TRAIT_ICONS); later traits keep the star
    icon: str | None = None
    # When it acts (not "on:" - YAML reads a bare `on` key as true)
    hook: str
    when: dict[str, Any] = {}
    effect: dict[str, float]
    # Unlocks at this Bond level (highest ever reached, so prestige keeps it)
    min_bond: int = 1
    # ...or after this many prestiges
    prestige: int = 0
    stacks: StacksDef | None = None
    # What the companion says after a run this trait boosted; none = its shared `perk` lines
    lines: list[str] = []

    @field_validator("hook")
    @classmethod
    def _known_hook(cls, hook: str) -> str:
        if hook not in EFFECTS:
            raise ValueError(f"unknown hook '{hook}' (expected: {', '.join(EFFECTS)})")
        return hook

    @field_validator("icon")
    @classmethod
    def _known_icon(cls, icon: str | None) -> str | None:
        if icon is not None and icon not in TRAIT_ICONS:
            known = ", ".join(sorted(TRAIT_ICONS))
            raise ValueError(f"unknown icon '{icon}' (the app can draw: {known})")
        return icon

    @field_validator("when")
    @classmethod
    def _known_conditions(cls, when: dict[str, Any]) -> dict[str, Any]:
        parsed = {}
        for name, value in when.items():
            condition = CONDITIONS.get(name)
            if condition is None:
                raise ValueError(
                    f"unknown condition '{name}' (expected one of: {', '.join(CONDITIONS)})"
                )
            try:
                parsed[name] = condition.parse(value)
            except ValueError as exc:
                raise ValueError(f"condition '{name}' {exc}") from None
        return parsed

    @model_validator(mode="after")
    def _effect_fits_hook(self) -> TraitDef:
        allowed = EFFECTS[self.hook]
        if len(self.effect) != 1:
            raise ValueError(f"'{self.id}': give exactly one effect (one of: {', '.join(allowed)})")
        kind, value = next(iter(self.effect.items()))
        if kind not in allowed:
            raise ValueError(
                f"'{self.id}': '{kind}' isn't a {self.hook} effect (expected: {', '.join(allowed)})"
            )
        if kind == "bond_multiplier" and value <= 1:
            raise ValueError(f"'{self.id}': bond_multiplier must be above 1 - a trait is a bonus")
        # An always-on Bond trait would just be a bigger number for everything
        if self.hook == "run" and not self.when:
            raise ValueError(f"'{self.id}': a run trait needs at least one condition")
        if self.stacks and self.stacks.max <= value:
            raise ValueError(f"'{self.id}': stacks.max must be above the effect's value")
        return self

    @property
    def effect_kind(self) -> str:
        return next(iter(self.effect))

    @property
    def value(self) -> float:
        return next(iter(self.effect.values()))

    def categories(self) -> list[str]:
        return self.when.get("category", [])

    def matches(self, ctx: RunContext) -> bool:
        return all(CONDITIONS[name].check(ctx, value) for name, value in self.when.items())

    def strength(self, ctx: RunContext) -> float:
        # The multiplier for this run (call matches() first). A growing trait adds its bonus
        # once per count, up to stacks.max.
        if self.stacks is None:
            return self.value
        count = max(1, COUNTS[self.stacks.per](ctx))
        return round(min(self.stacks.max, 1 + (self.value - 1) * count), 4)

    def unlocked(self, best_level: int, prestiges: int) -> bool:
        return best_level >= self.min_bond and prestiges >= self.prestige

    def value_label(self) -> str:
        # How the app shows it, e.g. "×1.25" or "up to ×1.3"
        if self.effect_kind == "bond_multiplier":
            top = self.stacks.max if self.stacks else self.value
            return f"{'up to ' if self.stacks else ''}×{top:g}"
        return f"{self.value:g}"


def check_unique_ids(traits: list[TraitDef]) -> list[TraitDef]:
    seen: set[str] = set()
    for trait in traits:
        if trait.id in seen:
            raise ValueError(f"two traits are called '{trait.id}'")
        seen.add(trait.id)
    return traits


@dataclass
class TraitResult:
    trait: TraitDef
    factor: float


@dataclass
class RunTraits:
    # Picks the trait (if any) that boosts one run. Only the strongest run trait applies,
    # so a companion with three Bond traits can't triple-dip.
    traits: list[TraitDef] = field(default_factory=list)

    def best(self, ctx: RunContext, best_level: int, prestiges: int) -> TraitResult | None:
        hits = [
            TraitResult(t, t.strength(ctx))
            for t in self.traits
            if t.hook == "run" and t.unlocked(best_level, prestiges) and t.matches(ctx)
        ]
        return max(hits, key=lambda r: r.factor, default=None)
