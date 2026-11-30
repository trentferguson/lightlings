from __future__ import annotations

from datetime import UTC, datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer

# Upper bound for goal-id lists the app sends back
MAX_GOAL_IDS = 1000

# The DB stores naive UTC. Serialize with an explicit "Z" so clients don't mistake it
# for their local time.
UtcDatetime = Annotated[
    datetime,
    PlainSerializer(
        lambda d: d.replace(tzinfo=UTC).isoformat().replace("+00:00", "Z"), return_type=str
    ),
]


class LevelView(BaseModel):
    level: int
    total_xp: int
    xp_into_level: int
    xp_for_next_level: int


class GoalView(BaseModel):
    id: str
    variant: str
    xp: int
    verify_method: str | None
    completed: bool
    source: str | None
    implied_by: str | None
    completed_at: UtcDatetime | None
    before_tracking: bool
    manually_checked: bool


class ContentView(BaseModel):
    id: str
    kind: str
    name: str
    expansion: str | None
    location: str | None
    available: bool
    goals: list[GoalView]
    # Nested content, e.g. a campaign's missions. Totals below include them.
    children: list[ContentView]
    completed_goals: int
    total_goals: int
    xp_earned: int
    xp_total: int


class FeedItem(BaseModel):
    goal_id: str
    content_id: str
    content_name: str
    kind: str
    parent_name: str | None
    variant: str
    completed_at: UtcDatetime
    source: str
    # Includes the XP of every implied rung that came with it
    xp: int
    implied: list[str]


class KindProgress(BaseModel):
    kind: str
    completed: int
    total: int


class TitleView(BaseModel):
    seal_id: str
    title: str
    color: str
    icon: str
    art: list[str]


class SummaryView(BaseModel):
    level: LevelView
    recent: list[FeedItem]
    # API-found completions the app hasn't celebrated yet (oldest first). Acknowledge
    # with POST /completions/seen after showing them.
    unseen: list[FeedItem]
    progress: list[KindProgress]
    account_name: str | None
    last_synced_at: UtcDatetime | None
    title: TitleView | None = None
    # "full" | "fresh"; null until chosen in onboarding
    history_mode: str | None = None
    # Why the last sync failed, for a banner on Home: "reauth" (sign in to Bungie again),
    # "maintenance" or "bungie" (not answering). Null once a sync works.
    sync_problem: str | None = None


class SeenRequest(BaseModel):
    # goal_ids from the unseen feed items - their implied rungs are marked too. Capped
    # well above the catalog's goal count, just to bound the request.
    goal_ids: list[str] = Field(max_length=MAX_GOAL_IDS)


class SeenResponse(BaseModel):
    marked: int


class MatchChanges(BaseModel):
    added: list[str]
    removed: list[str]
    updated: list[str]


class CheckResponse(BaseModel):
    changes: MatchChanges
    # Level after the change - compare with the previous one to trigger a level-up
    level: LevelView


class SyncResponse(BaseModel):
    status: str
    first_sync: bool
    newly_completed: list[str]
    records_newly_completed: int
    activities_added: int
    pgcrs_fetched: int
    errors: list[str]
    level: LevelView


class BountyView(BaseModel):
    id: str
    name: str
    description: str
    count: int
    progress: int
    bond_xp: int
    complete: bool
    claimed: bool


class BountiesView(BaseModel):
    week_start: UtcDatetime
    week_end: UtcDatetime
    bounties: list[BountyView]


class WishPart(BaseModel):
    text: str
    # The words the wish card picks out (the activity it's asking for)
    highlight: bool = False


class WishView(BaseModel):
    id: str
    # In the companion's voice, e.g. "I wish we could explore a lost sector!" - the
    # whole line, plain
    text: str
    # The same line split for the wish card: a small lead-in ("I wish we could"), if it
    # has one, then the rest in parts with the key words highlighted
    lead: str | None = None
    parts: list[WishPart] = []
    count: int
    progress: int
    bond_xp: int
    complete: bool
    # When the companion made this wish - only runs finished after this count
    made_at: UtcDatetime


class WishStateView(BaseModel):
    day_start: UtcDatetime
    day_end: UtcDatetime
    # Wishes granted since the daily reset (this one is number granted_today + 1)
    granted_today: int
    # Wishes per day (0 if no wish pool is configured)
    daily_limit: int
    # None if no wish pool is configured, or every wish for today is granted
    wish: WishView | None


class BondInfoView(BaseModel):
    # This round's level (starts over at 1 after a prestige)
    level: int
    total_xp: int
    xp_into_level: int
    xp_for_next_level: int | None
    prestige: int = 0
    # Highest level ever reached - what skins check
    best_level: int = 1


class PrestigeResponse(BaseModel):
    companion_id: str
    bond_before: BondInfoView
    bond_after: BondInfoView


class WishGrantResponse(BaseModel):
    companion_id: str
    bond_xp: int
    bond_before: BondInfoView
    bond_after: BondInfoView
    # The companion's next wish, made the moment this one was granted
    next: WishStateView


class BondModifier(BaseModel):
    label: str
    factor: float


class BondLogEntry(BaseModel):
    instance_id: int
    period: UtcDatetime
    companion_id: str
    activity_name: str
    category_name: str
    base_xp: int
    modifiers: list[BondModifier]
    xp: int
    # Stable modifier keys: solo, deathless, personal_best, first_this_week,
    # joined_midway, perk (one of the equipped companion's traits applied)
    tags: list[str] = []
    trait_id: str | None = None


class ExpeditionOffer(BaseModel):
    slot: int
    content_id: str
    activity: str
    location: str | None
    kind: str
    type_name: str
    fireteam: int
    # The bonus for each team size (index 0 = one companion), before the Bond weight
    fireteam_bonus: list[float] = []
    hours: float
    base_success: float
    # Per companion, on success
    bond_xp: int
    # Chance of bringing a trinket home, on success (0 = never)
    loot_chance: float = 0
    specialists: list[str]
    sent: bool


class RaidEncounterPreview(BaseModel):
    # None for a boss nobody has reached yet - the app shows "???"
    name: str | None
    boss: bool


class RaidLastTime(BaseModel):
    # How the latest earlier try at this raid went
    cleared: int
    total: int
    wiped_at: str | None
    # How many tries they gave it before giving up
    wiped_attempts: int | None = None


class RaidOffer(ExpeditionOffer):
    encounters: list[RaidEncounterPreview]
    last_time: RaidLastTime | None
    # The best odds anyone on the bench could get; None once it's sent
    best_chance: float | None


class RaidView(BaseModel):
    # locked (below unlock_level) | open | sent
    status: str
    unlock_level: int
    week_start: UtcDatetime
    week_end: UtcDatetime
    # None while locked
    offer: RaidOffer | None
    # This week's raid expedition once sent; result is cleared | wiped once it's back
    expedition_id: int | None
    result: str | None
    # Encounters cleared this week, once it's back
    cleared: int | None = None


class RaidEncounterPlayed(BaseModel):
    name: str
    boss: bool
    # cleared | wiped
    result: str
    # Tries it took, or wipes before they gave up
    attempts: int
    # Only the encounter that decided it (the wipe, or the last on a clear) has one
    line: str | None


class RaidProgress(BaseModel):
    # Encounters in the raid, and how many they got through
    total: int
    cleared: int
    # Only the ones they reached
    encounters: list[RaidEncounterPlayed]


class TrinketAbilityView(BaseModel):
    # An expedition bonus that works while someone on the fireteam displays it
    name: str
    description: str
    # EFFECT_KINDS in core/trinkets.py
    effect: str
    # A number, true for the on/off effects, a rarity for rarity_floor
    value: float | bool | str
    # Ready to show: "+3%", "×1.2", "-25%", "No repeats", "up to +8%"
    value_label: str
    # Expedition kinds it works on; empty = every one
    kinds: list[str]
    # When it works ("Fri–Mon", "Alone", "+2% per teammate"); None = always
    condition: str | None = None


class TrinketView(BaseModel):
    id: str
    name: str
    flavor: str
    rarity: str
    rarity_name: str
    color: str
    # Sprite, in the same format as companion frames
    width: int
    height: int
    palette: list[str]
    rows: list[str]
    ability: TrinketAbilityView | None = None
    # Set on level gifts: yours on reaching this player level
    gift_level: int | None = None


class CarriedTrinketView(BaseModel):
    companion_id: str
    trinket_id: str
    name: str
    rarity: str
    rarity_name: str
    color: str
    ability: TrinketAbilityView
    # Its conditions hold for this fireteam; an inactive one adds nothing
    active: bool = True
    # What it adds on this trip
    value_label: str


class ExpeditionLootView(BaseModel):
    # Shown once they're back - the engram's color
    rarity: str
    rarity_name: str
    color: str
    # Companion name
    finder: str
    # Revealed when the report is collected
    trinket: TrinketView | None


class ExpeditionView(BaseModel):
    id: int
    content_id: str
    activity: str
    kind: str
    type_name: str
    companion_ids: list[str]
    sent_at: UtcDatetime
    # Sooner than base_returns_at by every run you've finished since they left
    returns_at: UtcDatetime
    base_returns_at: UtcDatetime
    runs_counted: int
    chance: float
    # away | returned | collected
    status: str
    # None until they're back
    success: bool | None
    bond_xp: int | None
    report: list[str] | None
    # None until they're back, or if they found nothing
    loot: ExpeditionLootView | None = None
    # Raids only, once they're back
    raid: RaidProgress | None = None


class FriendshipView(BaseModel):
    companion_ids: list[str]
    trips: int
    # Tier name, or None before the first tier
    tier: str | None
    # 1 = the first tier, 0 = none yet; out of tier_count
    tier_rank: int
    tier_count: int
    bonus: float
    # The next tier and the trips it needs, or None at the top
    next_tier: str | None
    next_at: int | None
    # Previews only: False when this pair's bonus doesn't count (only the strongest few do)
    counts: bool = True


class ExpeditionsView(BaseModel):
    day_start: UtcDatetime
    day_end: UtcDatetime
    offers: list[ExpeditionOffer]
    # Out, or back and waiting to be collected
    expeditions: list[ExpeditionView]
    friendships: list[FriendshipView] = []
    # This week's raid; None when no raids are set up
    raid: RaidView | None = None


class ExpeditionFireteam(BaseModel):
    companion_ids: list[str] = Field(max_length=10)


class ChancePart(BaseModel):
    # base, fireteam, specialty, friends, trinkets, or cap (negative: the total was over
    # the cap)
    kind: str
    amount: float
    # fireteam only: the team's average best Bond level, which scaled it
    avg_bond: float | None = None


class ExpeditionPreview(BaseModel):
    # None if this fireteam can't go - `problem` says why
    chance: float | None
    problem: str | None
    # Where `chance` comes from; the amounts add up to it. Empty if it can't go.
    breakdown: list[ChancePart] = []
    friends: list[FriendshipView] = []
    # Trinkets the fireteam would bring (their bonuses are already in `chance`, `hours`
    # and `loot_chance`)
    trinkets: list[CarriedTrinketView] = []
    # Trip length and the chance of a trinket on success, after abilities; None if this
    # fireteam can't go
    hours: float | None = None
    loot_chance: float | None = None


class ExpeditionCollectResponse(BaseModel):
    expedition: ExpeditionView
    # Per companion on it, so the app can play a Bond level-up
    bond_before: dict[str, BondInfoView]
    bond_after: dict[str, BondInfoView]
    friendship_ups: list[FriendshipView] = []
    # Shown in the report and already marked seen, so no popup follows
    bond_ups: list[BondUp] = []


class ReadyBounty(BaseModel):
    id: str
    name: str
    bond_xp: int


class VariantRef(BaseModel):
    id: str
    name: str


class BondUp(BaseModel):
    companion_id: str
    companion_name: str
    from_level: int
    to_level: int
    variants_unlocked: list[VariantRef]


class LevelUp(BaseModel):
    from_level: int
    to_level: int


class UnlockedCompanion(BaseModel):
    id: str
    name: str
    unlock_level: int


class SealCompleted(BaseModel):
    id: str
    name: str
    title: str
    color: str
    icon: str
    art: list[str]


class CelebrationsView(BaseModel):
    completions: list[FeedItem]
    bounties_ready: list[ReadyBounty]
    bond_ups: list[BondUp]
    level_up: LevelUp | None
    companions_unlocked: list[UnlockedCompanion]
    # Level gifts reached with this level-up
    trinkets_gifted: list[TrinketView] = []
    # Seals completed since last time - ack with their ids
    seals_completed: list[SealCompleted] = []
    # Echo back in the ack so bounty announcements are tied to this week
    week_start: UtcDatetime


class SyncRunView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    started_at: UtcDatetime
    finished_at: UtcDatetime | None
    status: str
    error_message: str | None
    first_sync: bool
    records_newly_completed: int
    activities_added: int
    pgcrs_fetched: int
    completions_added: int
    # bungie_reauth_required, bungie_error or error, when status is "error"
    error_code: str | None


class SyncStartView(BaseModel):
    # False: the run is one already in progress, or one that finished a moment ago
    started: bool
    run: SyncRunView


class RarityView(BaseModel):
    id: str
    name: str
    color: str


class FirstFoundView(BaseModel):
    at: UtcDatetime
    # Companion name and destination name
    finder: str
    activity: str


class CollectionTrinket(TrinketView):
    # Where it drops, in words ("Dungeon expeditions")
    sources: list[str]
    found: bool
    count: int
    first_found: FirstFoundView | None


class CollectionView(BaseModel):
    rarities: list[RarityView]
    trinkets: list[CollectionTrinket]
    found: int
    total: int


class SealObjectiveView(BaseModel):
    name: str
    description: str
    progress: int
    target: int
    complete: bool


class SealView(BaseModel):
    id: str
    name: str
    title: str
    color: str
    icon: str
    art: list[str]
    objectives: list[SealObjectiveView]
    completed: int
    total: int
    complete: bool


class TriumphsView(BaseModel):
    seals: list[SealView]
    title: TitleView | None


class HistoryStart(BaseModel):
    level: int
    completions: int
    companions: int
    habitats: int


class HistoryView(BaseModel):
    mode: str | None
    # What each choice gives you right now (null when asked for without it)
    preview: dict[str, HistoryStart] | None


class AccountView(BaseModel):
    display_name: str | None
    # "Steam", "PlayStation"... (the platform Bungie lists the Destiny account under)
    platform: str | None
    # Runs from before this don't earn Bond
    tracking_started_at: UtcDatetime | None
