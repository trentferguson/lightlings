from __future__ import annotations

import logging
from dataclasses import dataclass, field, replace
from datetime import datetime

from sqlalchemy.orm import Session

from .db import ActivityRun, Completion, Goal, ManualCheck, RecordState, session_scope, utcnow
from .db.account import get_account

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    source: str  # "verified" | "manual"
    completed_at: datetime | None
    before_tracking: bool
    evidence: dict | None
    implied_by: str | None = None

    def rank(self) -> tuple:
        # Lower wins: verified over manual, own evidence over implied, then earliest
        # (an undated before-tracking completion counts as earliest)
        return (
            self.source != "verified",
            self.implied_by is not None,
            not self.before_tracking,
            self.completed_at or datetime.min,
        )


@dataclass
class MatchResult:
    # Goals completed by this run
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)


FULL = "full"
FRESH = "fresh"
HISTORY_MODES = (FULL, FRESH)


def account_history_mode() -> str:
    # Not chosen yet counts as full: it's what the first sync shows before onboarding
    account = get_account()
    return FRESH if account is not None and account.history_mode == FRESH else FULL


def desired_completions(db: Session, mode: str) -> dict[str, Candidate]:
    # What the completions table should hold under a history mode, without writing it.
    # Fresh mode drops everything from before tracking started: the table only ever holds
    # what counts, so XP, unlocks, seals and celebrations need no mode checks.
    account = get_account()
    tracking_started_at = account.tracking_started_at if account else None
    goals = db.query(Goal).all()
    return _resolve(goals, _direct_candidates(db, goals, tracking_started_at, mode == FRESH))


def run_matcher() -> MatchResult:
    # Rebuilds every completion from raw facts, manual checks and the catalog, then
    # diffs it into the table. Safe to run any time.
    mode = account_history_mode()
    with session_scope() as db:
        result = _apply(db, desired_completions(db, mode))

    if result.added or result.removed or result.updated:
        logger.info(
            "Matcher: %d added, %d removed, %d updated",
            len(result.added), len(result.removed), len(result.updated),
        )
    return result


def _direct_candidates(
    db: Session, goals: list[Goal], tracking_started_at: datetime | None, fresh: bool
) -> dict[str, list[Candidate]]:
    candidates: dict[str, list[Candidate]] = {}

    def add(goal_id: str, candidate: Candidate) -> None:
        candidates.setdefault(goal_id, []).append(candidate)

    # A triumph counts if it's complete on the account or any character
    record_goals = [g for g in goals if g.verify_method == "record"]
    record_rows: dict[int, list[RecordState]] = {}
    for row in db.query(RecordState).filter(
        RecordState.completed.is_(True),
        RecordState.record_hash.in_([g.record_hash for g in record_goals]),
    ):
        record_rows.setdefault(row.record_hash, []).append(row)

    for goal in record_goals:
        rows = record_rows.get(goal.record_hash)
        if fresh:
            # A character-scoped triumph can still be earned on a character made since
            rows = [r for r in rows or [] if not r.completed_before_tracking]
        if not rows:
            continue
        before = any(r.completed_before_tracking for r in rows)
        dated = [r for r in rows if r.first_completed_at is not None]
        first = min(dated, key=lambda r: r.first_completed_at) if dated else rows[0]
        add(goal.id, Candidate(
            source="verified",
            completed_at=None if before else first.first_completed_at,
            before_tracking=before,
            evidence={"record_hash": goal.record_hash, "character_id": first.character_id},
        ))

    activity_goals = [g for g in goals if g.verify_method == "activity"]
    all_hashes = {h for g in activity_goals for h in g.activity_hashes or []}
    earliest: dict[int, ActivityRun] = {}
    for run in _runs(db, all_hashes, tracking_started_at, fresh):
        current = earliest.get(run.activity_hash)
        if current is None or run.period < current.period:
            earliest[run.activity_hash] = run

    for goal in activity_goals:
        runs = [earliest[h] for h in goal.activity_hashes or [] if h in earliest]
        if not runs:
            continue
        run = min(runs, key=lambda r: r.period)
        add(goal.id, Candidate(
            source="verified",
            completed_at=run.period,
            before_tracking=tracking_started_at is None or run.period < tracking_started_at,
            evidence={"instance_id": run.instance_id, "character_id": run.character_id},
        ))

    if fresh:
        _add_run_checks(db, goals, tracking_started_at, add)

    for check in db.query(ManualCheck).all():
        add(check.goal_id, Candidate(
            source="manual",
            completed_at=check.checked_at,
            before_tracking=False,
            evidence=None,
        ))

    return candidates


def _runs(db: Session, hashes: set[int], tracking_started_at: datetime | None, fresh: bool):
    if fresh and tracking_started_at is None:
        return []
    query = db.query(ActivityRun).filter(
        ActivityRun.completed.is_(True), ActivityRun.activity_hash.in_(hashes)
    )
    if fresh:
        query = query.filter(ActivityRun.period >= tracking_started_at)
    return query.all()


def _add_run_checks(db: Session, goals: list[Goal], tracking_started_at: datetime | None, add):
    # Fresh mode only: a veteran's triumph is already complete and never changes, so a
    # triumph goal also counts a post-signup run that meets its rule. Close to Bungie's
    # rules, not identical; manual ticks cover the gaps. Flawless needs the PGCR, so it
    # shows up a sync after the run if the PGCR wasn't fetched yet.
    checked = [g for g in goals if g.run_check]
    all_hashes = {h for g in checked for h in g.run_check["hashes"]}
    runs = sorted(_runs(db, all_hashes, tracking_started_at, True), key=lambda r: r.period)

    for goal in checked:
        rule = goal.run_check
        hashes = set(rule["hashes"])
        run = next((
            r for r in runs
            if r.activity_hash in hashes
            and (not rule["solo"] or r.player_count == 1)
            and (not rule["flawless"] or (r.fireteam_deaths == 0 and r.started_from_beginning))
        ), None)
        if run is not None:
            add(goal.id, Candidate(
                source="verified",
                completed_at=run.period,
                before_tracking=False,
                evidence={"instance_id": run.instance_id, "character_id": run.character_id,
                          "run_check": True},
            ))


def _resolve(goals: list[Goal], direct: dict[str, list[Candidate]]) -> dict[str, Candidate]:
    # A goal with its own evidence also vouches for everything it implies
    implies = {g.id: g.implies for g in goals}
    candidates = {goal_id: list(c) for goal_id, c in direct.items()}

    for goal_id, own in direct.items():
        best_own = min(own, key=Candidate.rank)
        for implied_id in implies.get(goal_id, []):
            candidates.setdefault(implied_id, []).append(replace(best_own, implied_by=goal_id))

    return {goal_id: min(c, key=Candidate.rank) for goal_id, c in candidates.items()}


def _apply(db: Session, desired: dict[str, Candidate]) -> MatchResult:
    result = MatchResult()
    existing = {c.goal_id: c for c in db.query(Completion).all()}

    for goal_id, row in existing.items():
        if goal_id not in desired:
            db.delete(row)
            result.removed.append(goal_id)

    for goal_id, candidate in desired.items():
        fields = {
            "source": candidate.source,
            "completed_at": candidate.completed_at,
            "before_tracking": candidate.before_tracking,
            "evidence": candidate.evidence,
            "implied_by": candidate.implied_by,
        }
        row = existing.get(goal_id)
        if row is None:
            now = utcnow()
            # Only new API-found completions get celebrated; seen_at stays put on updates
            # so a manual -> verified upgrade isn't announced again
            born_seen = candidate.source == "manual" or candidate.before_tracking
            db.add(Completion(
                goal_id=goal_id, created_at=now, seen_at=now if born_seen else None, **fields
            ))
            result.added.append(goal_id)
        elif any(getattr(row, k) != v for k, v in fields.items()):
            for k, v in fields.items():
                setattr(row, k, v)
            result.updated.append(goal_id)

    result.added.sort()
    result.removed.sort()
    result.updated.sort()
    return result


def set_manual_check(goal_id: str, checked: bool) -> MatchResult:
    with session_scope() as db:
        if db.get(Goal, goal_id) is None:
            raise KeyError(f"Unknown goal '{goal_id}'")

        existing = db.get(ManualCheck, goal_id)
        if checked and existing is None:
            db.add(ManualCheck(goal_id=goal_id, checked_at=utcnow()))
        elif not checked and existing is not None:
            db.delete(existing)

    return run_matcher()
