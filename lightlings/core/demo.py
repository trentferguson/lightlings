from __future__ import annotations

# Demo mode: a fake account with believable history in its own database file, for
# testing the app without playing. Seeding only runs against a file named
# demo.sqlite, and simulating only works on the demo account, so real data is safe.
import logging
import random
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from .bond import EquipTimeline, bonds, load_bond_rules, max_bond_cost, run_awards
from .bounties import bounty_views, load_bounties, week_start
from .catalog import load_catalog
from .companion_state import current_state, set_active
from .companions import load_companions
from .db import (
    ActivityRun,
    BungieAccount,
    Character,
    CompanionEquip,
    Completion,
    Content,
    Expedition,
    Goal,
    RecordState,
    SyncRun,
    WishClaim,
    get_engine,
    init_db,
    reset_db,
    session_scope,
    utcnow,
)
from .db.account import get_account
from .matcher import run_matcher
from .wishes import GIFT_WISH_ID, day_start

logger = logging.getLogger(__name__)

DEMO_DB_FILENAME = "demo.sqlite"
# Real Bungie membership ids are huge positive numbers; 0 marks the demo account
DEMO_MEMBERSHIP_ID = 0
DEMO_NAME = "Demo Guardian#0000"
DEMO_CHARACTER_ID = 1001
# Fake runs get instance ids far above anything Bungie hands out
DEMO_INSTANCE_BASE = 9_000_000_000

# Activity modes from history (82 dungeon, 87 lost sector, 2 story, 3 strike, 5 Crucible)
DUNGEON_ACTIVITIES = {
    # Dungeons verify by triumph, so their activity hashes aren't in the catalog
    "Grasp of Avarice": 4078656646,
    "Duality": 2823159265,
    "Spire of the Watcher": 1262462921,
    "Ghosts of the Deep": 313828469,
    "Warlord's Ruin": 2004855007,
}


class DemoError(RuntimeError):
    pass


def is_demo_account(account: BungieAccount | None) -> bool:
    return account is not None and account.destiny_membership_id == DEMO_MEMBERSHIP_ID


def is_demo_database() -> bool:
    database = get_engine().url.database or ""
    return database.replace("\\", "/").endswith(DEMO_DB_FILENAME)


@dataclass
class SimKind:
    kind: str | None      # catalog content kind, None for non-catalog activities
    variant: str | None
    mode: int


SIM_KINDS = {
    "lost-sector": SimKind("lost_sector", "expert", 87),
    "lost-sector-master": SimKind("lost_sector", "master", 87),
    "mission": SimKind("mission", "normal", 2),
    "mission-legendary": SimKind("mission", "legendary", 2),
    "exotic": SimKind("exotic_mission", "clear", 2),
    "solo-op": SimKind("solo_op", "clear", 3),
    "dungeon": SimKind(None, None, 82),
    # Untracked, so it earns nothing - handy for checking the rules
    "crucible": SimKind(None, None, 5),
}


def pick_activity(db: Session, sim: SimKind, rng: random.Random,
                  content_id: str | None = None) -> tuple[str, int]:
    if sim.mode == 82:
        if content_id and content_id not in DUNGEON_ACTIVITIES:
            raise DemoError(f"No demo dungeon named '{content_id}' "
                            f"(choose from: {', '.join(sorted(DUNGEON_ACTIVITIES))})")
        name = content_id or rng.choice(sorted(DUNGEON_ACTIVITIES))
        return name, DUNGEON_ACTIVITIES[name]
    if sim.kind is None:
        return "Crucible match", 1_234_567
    query = (
        db.query(Content.id, Content.name, Goal.activity_hashes)
        .join(Goal, Goal.content_id == Content.id)
        .filter(Content.kind == sim.kind, Goal.variant == sim.variant,
                Goal.verify_method == "activity")
        .order_by(Content.id)
    )
    if content_id:
        query = query.filter(Content.id == content_id)
    rows = query.all()
    if not rows:
        raise DemoError(f"No catalog {sim.kind} matching '{content_id}'" if content_id
                        else f"No catalog {sim.kind}/{sim.variant} activities")
    _, name, hashes = rng.choice(rows)
    return name, hashes[0]


def sim_activities(db: Session) -> dict[str, list[tuple[str, str]]]:
    # {kind: [(activity id, name)]} - what `content_id` accepts for each simulate kind
    options: dict[str, list[tuple[str, str]]] = {}
    for kind, sim in SIM_KINDS.items():
        if sim.mode == 82:
            options[kind] = [(name, name) for name in sorted(DUNGEON_ACTIVITIES)]
        elif sim.kind is None:
            options[kind] = []
        else:
            rows = (
                db.query(Content.id, Content.name)
                .join(Goal, Goal.content_id == Content.id)
                .filter(Content.kind == sim.kind, Goal.variant == sim.variant,
                        Goal.verify_method == "activity")
                .order_by(Content.name)
            )
            options[kind] = [(content_id, name) for content_id, name in rows]
    return options


def _next_instance_id(db: Session) -> int:
    highest = db.query(func.max(ActivityRun.instance_id)).scalar() or 0
    return max(highest, DEMO_INSTANCE_BASE) + 1


def add_run(db: Session, sim: SimKind, *, name_hash: tuple[str, int], when: datetime,
            solo: bool = True, deaths: int = 0, joined_midway: bool = False,
            time_played: int = 600, completed: bool = True) -> ActivityRun:
    _, activity_hash = name_hash
    run = ActivityRun(
        instance_id=_next_instance_id(db),
        character_id=DEMO_CHARACTER_ID,
        activity_hash=activity_hash,
        mode=sim.mode,
        period=when,
        completed=completed,
        completion_reason=0 if completed else 2,
        deaths=deaths,
        player_count=1 if solo else 3,
        start_seconds=240 if joined_midway else 0,
        time_played_seconds=time_played,
    )
    db.add(run)
    db.flush()
    return run


def seed_demo(seed: int = 7) -> dict:
    if not is_demo_database():
        raise DemoError(
            f"Refusing to seed: the active database isn't {DEMO_DB_FILENAME}. "
            "Run with --demo."
        )
    return _seed(seed)


def seed_review_account() -> dict:
    # Hosted App Review account (core/signin.py review_signin): its own users/<id>.sqlite,
    # so the demo.sqlite guard can't apply. Checked against shared.sqlite instead.
    from .config import load_config
    from .db import current_user_id
    from .db.shared import User, shared_session_scope

    user_id = current_user_id()
    with shared_session_scope() as db:
        user = db.get(User, user_id)
        is_review_user = user is not None and user.bungie_membership_id == DEMO_MEMBERSHIP_ID
    if not load_config().hosted or not is_review_user:
        raise DemoError("Refusing to seed: not the hosted review account")
    return _seed(7)


def _seed(seed: int) -> dict:
    # Wipes the current database. Only the guarded functions above call it.
    rng = random.Random(seed)
    now = utcnow()
    tracking_start = now - timedelta(days=21)

    # Clean slate - this is the demo file, so wiping is safe
    reset_db(get_engine())
    init_db()
    load_catalog()
    load_companions()
    load_bond_rules()
    load_bounties()

    with session_scope() as db:
        db.add(BungieAccount(
            id=1,
            bungie_membership_id=DEMO_MEMBERSHIP_ID,
            membership_type=3,
            destiny_membership_id=DEMO_MEMBERSHIP_ID,
            display_name=DEMO_NAME,
            # Expired, no refresh token: background sync skips this account
            access_token="demo",
            access_expires_at=now - timedelta(days=1),
            refresh_token=None,
            refresh_expires_at=None,
            last_synced_at=now - timedelta(minutes=5),
            tracking_started_at=tracking_start,
            # Already onboarded: a null mode sends the app to onboarding, whose sync can't run
            history_mode="full",
        ))
        db.add(Character(character_id=DEMO_CHARACTER_ID, class_type=1, light=280,
                         deleted=False, date_last_played=now, history_backfilled=True))
        db.add(SyncRun(started_at=tracking_start, finished_at=tracking_start,
                       status="success", first_sync=True))

        # Old dungeon triumphs done before tracking - level without Bond
        dungeon_records = {
            "grasp-of-avarice": ("clear", "solo"),
            "prophecy": ("clear", "flawless", "solo", "solo_flawless"),
            "duality": ("clear",),
            "spire-of-the-watcher": ("clear", "flawless"),
        }
        for content_id, variants in dungeon_records.items():
            for variant in variants:
                goal = db.get(Goal, f"{content_id}:{variant}")
                db.add(RecordState(record_hash=goal.record_hash, character_id=0, state=0,
                                   completed=True, completed_before_tracking=True))

        # Companion history: chicken from the start, engram for the last 10 days
        db.add(CompanionEquip(companion_id="chicken", equipped_at=tracking_start))
        db.add(CompanionEquip(companion_id="engram", equipped_at=now - timedelta(days=10)))

        # Three weeks of play: a campaign on Legendary, lots of lost sectors, some exotics,
        # Solo Ops and dungeons - a mix of solo/fireteam, deaths, and repeat runs getting
        # faster so personal bests show up
        plan = (
            [("mission-legendary", 1)] * 10
            + [("lost-sector", 1)] * 14
            + [("lost-sector-master", 1)] * 6
            + [("exotic", 1)] * 4
            + [("solo-op", 1)] * 4
            + [("dungeon", 1)] * 3
        )
        rng.shuffle(plan)
        # Spread over the weeks before this one, so this week's bounties start partly done
        # (by the two runs below) and simulate can finish them
        history_hours = (week_start(now) - tracking_start).total_seconds() / 3600 - 8
        for i, (kind, _) in enumerate(plan):
            sim = SIM_KINDS[kind]
            when = tracking_start + timedelta(hours=4 + i * history_hours / len(plan))
            add_run(db, sim, name_hash=pick_activity(db, sim, rng), when=when,
                    solo=rng.random() < 0.8, deaths=rng.choice([0, 0, 0, 1, 2]),
                    time_played=rng.randint(420, 1500))

        # A couple of runs this week so bounties show progress
        for hours_ago, kind in ((30, "lost-sector"), (6, "mission-legendary")):
            sim = SIM_KINDS[kind]
            add_run(db, sim, name_hash=pick_activity(db, sim, rng),
                    when=now - timedelta(hours=hours_ago))

    run_matcher()
    with session_scope() as db:
        # Two expeditions already collected, so Collections and the Display section have
        # something in them
        for days_ago, slot, content_id, kind, trinket_id, rarity in (
            (6, 0, "ls-perdition", "lost_sector", "tower-token", "common"),
            (4, 1, "duality", "dungeon", "ghostlight-lantern", "rare"),
        ):
            sent = now - timedelta(days=days_ago, hours=14)
            db.add(Expedition(
                day_start=day_start(sent), slot=slot, content_id=content_id, kind=kind,
                companion_ids=["chicken"], sent_at=sent,
                base_returns_at=sent + timedelta(hours=4), chance=0.8, success=True,
                bond_xp=60, report=["Chicken set off.", "Chicken found something shiny."],
                collected_at=sent + timedelta(hours=5),
                loot={"trinket_id": trinket_id, "rarity": rarity, "finder": "chicken"},
            ))
    with session_scope() as db:
        # Pretend the app has already celebrated everything seeded
        for completion in db.query(Completion).filter(Completion.seen_at.is_(None)):
            completion.seen_at = now
        set_active(db, "engram", "original")

    return demo_summary()


def simulate_run(kind: str, *, content_id: str | None = None, solo: bool = True,
                 deaths: int = 0, joined_midway: bool = False, days_ago: float = 0,
                 time_played: int | None = None, completed: bool = True) -> dict:
    account = get_account()
    if not is_demo_account(account):
        raise DemoError("Refusing to simulate: the linked account isn't the demo account. "
                        "Run with --demo (and seed it first with: demo).")
    sim = SIM_KINDS.get(kind)
    if sim is None:
        raise DemoError(f"Unknown kind '{kind}' (choose from: {', '.join(SIM_KINDS)})")

    rng = random.Random()
    played = time_played or rng.randint(420, 1500)
    # A simulated run has just *finished*: Bungie's `period` is the start time, so back
    # it up by the time played. Starting it "now" would put its end in the future, and a
    # run could fulfil the next wish too (wishes count runs finishing after they're made).
    when = utcnow() - timedelta(days=days_ago, seconds=played)
    with session_scope() as db:
        name_hash = pick_activity(db, sim, rng, content_id)
        run = add_run(db, sim, name_hash=name_hash, when=when, solo=solo, deaths=deaths,
                      joined_midway=joined_midway, completed=completed,
                      time_played=played)
        instance_id = run.instance_id
        _credit_equipped(db, when)

    # Like a real sync: turn the new run into completions (unseen, so the app
    # celebrates them)
    added = run_matcher().added

    with session_scope() as db:
        award = next((a for a in run_awards(db) if a.instance_id == instance_id), None)
    return {
        "activity": name_hash[0],
        "when": when,
        "completions_added": added,
        "bond_award": award,
        **demo_summary(),
    }


def _credit_equipped(db: Session, when: datetime) -> None:
    # Bond goes to whoever was equipped when a run *started*, and a simulated run started
    # minutes ago, so a companion swapped in since would miss out. A blip in the equip
    # timeline at the run's start credits the current one; every other run keeps its own.
    timeline = EquipTimeline(db)
    current, before = timeline.at(utcnow()), timeline.at(when)
    if current is None or before is None or current == before:
        return
    db.add(CompanionEquip(companion_id=current, equipped_at=when))
    db.add(CompanionEquip(companion_id=before, equipped_at=when + timedelta(microseconds=1)))


def return_expeditions() -> int:
    # Brings every expedition that's still out home right now, so the collect flow can
    # be tested without waiting. Shifts the whole trip earlier rather than shortening
    # it, so the duration and run speed-up math stay real.
    if not is_demo_account(get_account()):
        raise DemoError("Refusing to return expeditions: the linked account isn't the demo "
                        "account. Run with --demo.")
    now = utcnow()
    returned = 0
    with session_scope() as db:
        for expedition in db.query(Expedition).filter(Expedition.collected_at.is_(None)):
            if expedition.base_returns_at > now:
                shift = expedition.base_returns_at - now + timedelta(seconds=1)
                expedition.sent_at -= shift
                expedition.base_returns_at -= shift
                returned += 1
    return returned


def grant_bond(companion_id: str, xp: int | None = None) -> int:
    # Gives a companion Bond without playing - by default exactly enough to reach max in
    # its current round, so Prestige can be tried. Stored as a granted wish on a
    # long-past day, which only ever counts toward Bond.
    if not is_demo_account(get_account()):
        raise DemoError("Refusing to grant Bond: the linked account isn't the demo account. "
                        "Run with --demo.")
    with session_scope() as db:
        bond = bonds(db).get(companion_id)
        if bond is None:
            raise DemoError(f"Unknown companion '{companion_id}'")
        if xp is None:
            xp = max(0, (bond.prestige + 1) * max_bond_cost() - bond.total_xp)
        gifts = db.query(WishClaim).filter(WishClaim.wish_id == GIFT_WISH_ID).count()
        db.add(WishClaim(
            day_start=datetime(2000, 1, 1) + timedelta(days=gifts), index=0,
            wish_id=GIFT_WISH_ID, companion_id=companion_id, bond_xp=xp,
        ))
    return xp


def demo_summary() -> dict:
    with session_scope() as db:
        level, all_bonds, active = current_state(db)
        bounties = bounty_views(db)["bounties"]
        return {
            "level": level,
            "active": active,
            "bonds": {cid: b.level for cid, b in all_bonds.items()},
            "bond_xp": {cid: b.total_xp for cid, b in all_bonds.items()},
            "bounties": [(b["name"], b["progress"], b["count"], b["claimed"]) for b in bounties],
        }
