from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, utcnow
from .crypto import EncryptedText

# Catalog: what exists to do. Loaded from content/*.yaml, never edited at runtime.


class Content(Base):
    __tablename__ = "content"

    # Slug from the YAML, e.g. "grasp-of-avarice"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str] = mapped_column(String, nullable=False, index=True)

    # Missions point at their campaign
    parent_id: Mapped[str | None] = mapped_column(
        ForeignKey("content.id"), nullable=True, index=True
    )

    name: Mapped[str] = mapped_column(String, nullable=False)
    expansion: Mapped[str | None] = mapped_column(String, nullable=True)
    # Destination, e.g. "Europa", for grouping lost sectors and Solo Ops
    location: Mapped[str | None] = mapped_column(String, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # False for vaulted content
    available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    goals: Mapped[list[Goal]] = relationship(
        back_populates="content", order_by="Goal.sort_order"
    )
    children: Mapped[list[Content]] = relationship(
        back_populates="parent", order_by="Content.sort_order"
    )
    parent: Mapped[Content | None] = relationship(
        back_populates="children", remote_side="Content.id"
    )


class Goal(Base):
    __tablename__ = "goals"

    # "<content_id>:<variant>", e.g. "grasp-of-avarice:solo_flawless"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    content_id: Mapped[str] = mapped_column(
        ForeignKey("content.id"), nullable=False, index=True
    )
    variant: Mapped[str] = mapped_column(String, nullable=False)
    xp: Mapped[int] = mapped_column(Integer, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Goal ids completed along with this one (the full chain, resolved at load time)
    implies: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    # "record", "activity", or None for manual-only goals
    verify_method: Mapped[str | None] = mapped_column(String, nullable=True)
    record_hash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    activity_hashes: Mapped[list[int] | None] = mapped_column(JSON, nullable=True)
    # A triumph can't be earned twice, so in fresh mode a triumph goal is also detected
    # from runs: {"hashes": [...], "solo": bool, "flawless": bool} (`run:` in the YAML)
    run_check: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)

    content: Mapped[Content] = relationship(back_populates="goals")


# Completions: derived by the matcher, never written directly. XP isn't stored
# either - it's the sum of goal.xp over completed goals.


class Meta(Base):
    # Facts about the file itself, e.g. which catalog was last written (catalog_hash).
    # Losing a row just means the catalog gets rewritten on the next start.
    __tablename__ = "meta"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String, nullable=False)


class Preference(Base):
    # App settings (the active companion etc). Not account data, so switching Bungie
    # accounts leaves them alone.
    __tablename__ = "preferences"

    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class CompanionEquip(Base):
    # When each companion was equipped, so Bond goes to whoever had it equipped when a
    # run happened, even if sync only finds it hours later.
    __tablename__ = "companion_equips"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    companion_id: Mapped[str] = mapped_column(String, nullable=False)
    equipped_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow, index=True
    )


class BountyClaim(Base):
    # A claimed weekly bounty. The weekly set is derived from the week, so claims are
    # the only bounty state stored.
    __tablename__ = "bounty_claims"
    __table_args__ = (UniqueConstraint("bounty_id", "week_start"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    bounty_id: Mapped[str] = mapped_column(String, nullable=False)
    week_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    # Whoever was equipped when it was claimed gets the Bond
    companion_id: Mapped[str] = mapped_column(String, nullable=False)
    bond_xp: Mapped[int] = mapped_column(Integer, nullable=False)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class WishClaim(Base):
    # A granted wish. Which wish comes next is derived (seeded by the day and how many
    # were granted), so only grants are stored. `index` is its place in the day's chain.
    __tablename__ = "wish_claims"
    __table_args__ = (UniqueConstraint("day_start", "index"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    day_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    index: Mapped[int] = mapped_column(Integer, nullable=False)
    wish_id: Mapped[str] = mapped_column(String, nullable=False)
    # Whoever was equipped when it was granted gets the Bond
    companion_id: Mapped[str] = mapped_column(String, nullable=False)
    bond_xp: Mapped[int] = mapped_column(Integer, nullable=False)
    claimed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Expedition(Base):
    # Benched companions sent on a board offer. The board is derived, so sent
    # expeditions are the only state. The outcome is rolled and the report written at
    # send, so tuning later never rewrites history. The return time is derived too:
    # base_returns_at minus a speed-up per run since (see core/expeditions.py).
    __tablename__ = "expeditions"
    __table_args__ = (UniqueConstraint("day_start", "slot"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Which offer this was: that day's board, position `slot`
    day_start: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    slot: Mapped[int] = mapped_column(Integer, nullable=False)
    content_id: Mapped[str] = mapped_column(String, nullable=False)
    kind: Mapped[str] = mapped_column(String, nullable=False)
    companion_ids: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    base_returns_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    chance: Mapped[float] = mapped_column(Float, nullable=False)
    success: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Bond for each companion on it, credited when collected
    bond_xp: Mapped[int] = mapped_column(Integer, nullable=False)
    report: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    collected_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # What they found, rolled at send: {"trinket_id", "rarity", "finder"}, or None for
    # no drop. The rarity is kept so the engram's color shows before the reveal.
    # none_as_null makes "no drop" SQL NULL, so `loot IS NOT NULL` works.
    loot: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    # Raids only: how far they got, rolled at send - {"total", "cleared", "encounters":
    # [{"name", "boss", "result", "attempts", "line"}]} for each encounter they reached
    raid: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    # A comms_relay trinket's multiplier on the speed-up per run, fixed at send; None = 1
    speedup: Mapped[float | None] = mapped_column(Float, nullable=True)


class CompanionPrestige(Base):
    # A companion taken past max Bond: its hearts start over (skins stay) and the first
    # prestige unlocks a second display spot. Stored because it's a choice - Bond itself
    # stays derived.
    __tablename__ = "companion_prestiges"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    companion_id: Mapped[str] = mapped_column(String, nullable=False, index=True)
    prestiged_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    bond_xp_at: Mapped[int] = mapped_column(Integer, nullable=False)


class ManualCheck(Base):
    # A goal ticked off by hand - an input to the matcher
    __tablename__ = "manual_checks"

    goal_id: Mapped[str] = mapped_column(ForeignKey("goals.id"), primary_key=True)
    checked_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)


class Completion(Base):
    __tablename__ = "completions"

    goal_id: Mapped[str] = mapped_column(ForeignKey("goals.id"), primary_key=True)

    # Best-known completion time: run date for activities, first sync that saw it for
    # triumphs, click time for manual checks. None = done before tracking, date unknown.
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)

    # Done before the first sync: counts for XP and progress, but stays out of the
    # recent feed
    before_tracking: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # "verified" (API-proven) or "manual" (self-reported). Same XP either way.
    source: Mapped[str] = mapped_column(String, nullable=False)

    # Set when this came from completing a higher variant, e.g. "grasp-of-avarice:clear"
    # implied by "grasp-of-avarice:solo_flawless"
    implied_by: Mapped[str | None] = mapped_column(
        ForeignKey("goals.id"), nullable=True
    )

    # What proved it, e.g. {"record_hash": 3718971745} or {"instance_id": 1234}
    evidence: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    # When the app acknowledged it. None = found by sync but not celebrated yet. Manual
    # and before-tracking completions are born seen.
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )


# Raw Bungie facts: written by sync, read by the matcher.


class BungieAccount(Base):
    # Single row: the linked Bungie account and its OAuth tokens
    __tablename__ = "bungie_account"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    bungie_membership_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    membership_type: Mapped[int] = mapped_column(Integer, nullable=False)
    destiny_membership_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)

    # Encrypted when LL_TOKEN_KEY is set; None when it can't be decrypted
    access_token: Mapped[str] = mapped_column(EncryptedText, nullable=False)
    access_expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    # Only Confidential Bungie apps get refresh tokens
    refresh_token: Mapped[str | None] = mapped_column(EncryptedText, nullable=True)
    refresh_expires_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # First sync time - anything completed earlier is "before tracking"
    tracking_started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Hosted: signed in and Bungie now reports a different Destiny membership (e.g. a
    # cross-save switch). Sync keeps using the current one until the player chooses.
    pending_destiny_membership_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    pending_membership_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # "full" (history counts) or "fresh" (only what's done after tracking started); None
    # until the player chooses, which counts as full
    history_mode: Mapped[str | None] = mapped_column(String, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )


class RecordState(Base):
    # Latest state of every triumph, not just catalog ones (~6k rows), so goals added
    # later still get an accurate first_completed_at.
    __tablename__ = "record_states"

    record_hash: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    # 0 = profile-scoped, otherwise a character id (newer dungeons are character-scoped)
    character_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)

    state: Mapped[int] = mapped_column(Integer, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, index=True)

    # When sync first saw it complete (the API has no completion date)
    first_completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # Complete on the first sync: counts for progress but has no real date
    completed_before_tracking: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, default=utcnow
    )


class ActivityRun(Base):
    # One activity from a character's history. Keyed per character because Bungie
    # sometimes lists the same instance under two characters, each with its own values.
    __tablename__ = "activity_runs"

    instance_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    character_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)

    activity_hash: Mapped[int] = mapped_column(BigInteger, nullable=False, index=True)
    director_activity_hash: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    mode: Mapped[int | None] = mapped_column(Integer, nullable=True)

    period: Mapped[datetime] = mapped_column(DateTime, nullable=False, index=True)
    # This player was there when the activity ended
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # Raw completionReason (0 = objective completed, 2 = failed, 255 = unknown)
    completion_reason: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deaths: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Seconds into the activity this player joined (0 = from the start)
    start_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)
    time_played_seconds: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # Players in the activity: from history, refined by the PGCR when there is one
    player_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # PGCR facts. Only fetched for completed runs from after tracking that earn Bond or
    # match a catalog goal, so a long history doesn't mean thousands of calls.
    fireteam_deaths: Mapped[int | None] = mapped_column(Integer, nullable=True)
    started_from_beginning: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # This character's kill breakdown from the PGCR, for playstyle traits:
    # {kills, precision, grenade, melee, super, ability}
    pgcr_stats: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    pgcr_fetched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Character(Base):
    # Every character on the account, deleted ones included (their history still counts)
    __tablename__ = "characters"

    character_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    # 0 Titan, 1 Hunter, 2 Warlock; unknown for deleted characters
    class_type: Mapped[int | None] = mapped_column(Integer, nullable=True)
    light: Mapped[int | None] = mapped_column(Integer, nullable=True)
    deleted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    date_last_played: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # True once history is paged to the end. Until then sync keeps paging past runs it
    # has, so an interrupted first sync can't leave a gap.
    history_backfilled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    last_history_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class SyncRun(Base):
    # One row per sync attempt (drives "last synced" in the app)
    __tablename__ = "sync_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    # "running", "success", "partial" (some characters/PGCRs failed), or "error"
    status: Mapped[str] = mapped_column(String, nullable=False, default="running")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    first_sync: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    records_newly_completed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    activities_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    pgcrs_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Goals the matcher newly completed (records_newly_completed counts raw triumphs)
    completions_added: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default="0"
    )
    # For the app: bungie_reauth_required, bungie_maintenance, bungie_error or error
    error_code: Mapped[str | None] = mapped_column(String, nullable=True)
