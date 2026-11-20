from __future__ import annotations

from dataclasses import dataclass

# Each level costs a bit more than the last (55 XP for 1->2, then 7 more each
# time). Tuned so 100% of the catalog lands at level 50 - if the catalog total
# changes a lot, re-solve BASE_LEVEL_COST (keep the step).
BASE_LEVEL_COST = 55
LEVEL_COST_STEP = 7


@dataclass(frozen=True)
class LevelInfo:
    level: int
    total_xp: int
    xp_into_level: int
    xp_for_next_level: int


def level_cost(level: int) -> int:
    return BASE_LEVEL_COST + LEVEL_COST_STEP * (level - 1)


def level_for_xp(total_xp: int) -> LevelInfo:
    level = 1
    remaining = total_xp
    while remaining >= level_cost(level):
        remaining -= level_cost(level)
        level += 1
    return LevelInfo(
        level=level,
        total_xp=total_xp,
        xp_into_level=remaining,
        xp_for_next_level=level_cost(level),
    )
