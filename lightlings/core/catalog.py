from __future__ import annotations

import hashlib
import json
import logging
import threading
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from pydantic import BaseModel, model_validator
from sqlalchemy.orm import Session

from .config.env import getenv
from .db import Completion, Content, Expedition, Goal, ManualCheck, Meta, session_scope

logger = logging.getLogger(__name__)

CONTENT_DIR_ENV_VAR = "LL_CONTENT_DIR"

DEFAULT_CONTENT_DIR = Path("content")

KIND_BY_KEY = {
    "dungeons": "dungeon",
    "campaigns": "campaign",
    "exotic_missions": "exotic_mission",
    "lost_sectors": "lost_sector",
    "solo_ops": "solo_op",
    "distortions": "distortion",
}

# Kind given to nested `missions:` under a parent item
CHILD_KIND = "mission"

CATALOG_HASH_KEY = "catalog_hash"

# Part of the hash: bump it when write_catalog() starts writing rows differently, so
# every database rewrites its catalog even though the YAML didn't change
CATALOG_FORMAT = 2


class RunRuleDef(BaseModel):
    # How a run earns this variant in fresh mode. The runs come from the `of` variant's
    # activity hashes, or the item's `activities:` when that goal is a triumph.
    of: str | None = None
    solo: bool = False
    flawless: bool = False


class VariantDef(BaseModel):
    xp: int
    implies: list[str] = []
    run: RunRuleDef | None = None


class GoalDef(BaseModel):
    record: int | None = None
    activity: list[int] | None = None
    xp: int | None = None

    @model_validator(mode="after")
    def _one_verify_method(self) -> GoalDef:
        if self.record is not None and self.activity is not None:
            raise ValueError("goal can verify by record or activity, not both")
        return self


class ItemDef(BaseModel):
    id: str
    name: str
    expansion: str | None = None
    location: str | None = None
    available: bool = True
    # The activity's hashes, for triumph-only content: fresh mode detects its goals from
    # runs (see RunRuleDef)
    activities: list[int] | None = None
    # A null goal (e.g. `legendary:`) is a manual-only goal. Parents like campaigns
    # usually have no goals of their own - their missions do.
    goals: dict[str, GoalDef | None] = {}
    missions: list[ItemDef] = []


@dataclass
class ParsedItem:
    kind: str
    item: ItemDef
    parent_id: str | None
    # Position among siblings: release order for top-level, mission order for children
    sort_order: int


@dataclass
class CatalogStats:
    files: int = 0
    content: int = 0
    goals: int = 0
    orphaned_content: list[str] = field(default_factory=list)
    orphaned_goals: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class Catalog:
    # The parsed YAML as rows to write. Parsed once per process, written into each
    # database whose stored hash differs (core/ready.py).
    content: list[dict]  # parents before their children, for the foreign key
    goals: list[dict]
    # Old id -> current id, fully resolved. Content renames are expanded into goal
    # renames here, so writing only has to move rows.
    goal_renames: dict[str, str]
    content_renames: dict[str, str]
    files: int
    hash: str


def get_content_dir() -> Path:
    raw = getenv(CONTENT_DIR_ENV_VAR)
    return Path(raw) if raw else DEFAULT_CONTENT_DIR


def _implied_closure(variant: str, variants: dict[str, VariantDef]) -> list[str]:
    seen: list[str] = []
    stack = list(variants[variant].implies)
    while stack:
        current = stack.pop()
        if current == variant:
            raise ValueError(f"variant '{variant}' implies itself (cycle)")
        if current in seen:
            continue
        seen.append(current)
        stack.extend(variants[current].implies)
    return seen


def _parse_file(
    path: Path,
) -> tuple[dict[str, VariantDef], list[ParsedItem], dict[str, str]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(raw, dict):
        raise ValueError(f"{path.name}: root must be a mapping")

    renames = raw.pop("renames", None) or {}
    if not isinstance(renames, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in renames.items()
    ):
        raise ValueError(f"{path.name}: renames must map old ids to new ids")

    variants = {
        name: VariantDef.model_validate(v) for name, v in (raw.pop("variants", None) or {}).items()
    }
    for name, v in variants.items():
        unknown = set(v.implies) - variants.keys()
        if unknown:
            raise ValueError(f"{path.name}: variant '{name}' implies unknown {sorted(unknown)}")
        if v.run and v.run.of is not None and v.run.of not in variants:
            raise ValueError(f"{path.name}: variant '{name}' runs of unknown '{v.run.of}'")

    def check_variants(item: ItemDef) -> None:
        unknown = set(item.goals) - variants.keys()
        if unknown:
            raise ValueError(f"{path.name}: '{item.id}' uses unknown variants {sorted(unknown)}")

    items: list[ParsedItem] = []
    for key, entries in raw.items():
        kind = KIND_BY_KEY.get(key)
        if kind is None:
            raise ValueError(
                f"{path.name}: unknown top-level key '{key}' "
                f"(known: {sorted(KIND_BY_KEY)}, variants, renames)"
            )
        for position, entry in enumerate(entries or []):
            item = ItemDef.model_validate(entry)
            check_variants(item)
            # Parent first, so its row exists for the children's foreign key
            items.append(ParsedItem(kind, item, None, position))
            for child_position, child in enumerate(item.missions):
                check_variants(child)
                items.append(ParsedItem(CHILD_KIND, child, item.id, child_position))

    return variants, items, renames


def _build_goals(
    item: ItemDef, variants: dict[str, VariantDef], variant_order: list[str]
) -> list[dict]:
    goals: list[dict] = []
    for variant, goal_def in item.goals.items():
        goal_def = goal_def or GoalDef()

        implies = [
            f"{item.id}:{v}"
            for v in _implied_closure(variant, variants)
            if v in item.goals
        ]

        if goal_def.record is not None:
            verify_method = "record"
        elif goal_def.activity is not None:
            verify_method = "activity"
        else:
            verify_method = None

        # Only triumph goals: activity goals are runs already, and a manual-only goal
        # shouldn't verify itself in fresh mode but not in full
        run_check = None
        rule = variants[variant].run
        if rule is not None and verify_method == "record":
            source = item.goals.get(rule.of) if rule.of else None
            hashes = (source.activity if source else None) or item.activities
            if hashes:
                run_check = {"hashes": hashes, "solo": rule.solo, "flawless": rule.flawless}

        goals.append(
            {
                "id": f"{item.id}:{variant}",
                "content_id": item.id,
                "variant": variant,
                "xp": goal_def.xp if goal_def.xp is not None else variants[variant].xp,
                "sort_order": variant_order.index(variant),
                "implies": implies,
                "verify_method": verify_method,
                "record_hash": goal_def.record,
                "activity_hashes": goal_def.activity,
                "run_check": run_check,
            }
        )
    return goals


def parse_catalog(content_dir: Path | None = None) -> Catalog:
    content_dir = content_dir or get_content_dir()
    content: list[dict] = []
    goals: list[dict] = []
    renames: dict[str, str] = {}
    seen_ids: set[str] = set()
    files = 0

    for path in sorted(content_dir.glob("*.yaml")):
        variants, items, file_renames = _parse_file(path)
        variant_order = list(variants)
        files += 1

        for entry in items:
            item = entry.item
            if item.id in seen_ids:
                raise ValueError(f"{path.name}: duplicate content id '{item.id}'")
            seen_ids.add(item.id)
            content.append(
                {
                    "id": item.id,
                    "kind": entry.kind,
                    "parent_id": entry.parent_id,
                    "name": item.name,
                    "expansion": item.expansion,
                    "location": item.location,
                    "sort_order": entry.sort_order,
                    "available": item.available,
                }
            )
            goals.extend(_build_goals(item, variants, variant_order))

        for old, new in file_renames.items():
            if renames.get(old, new) != new:
                raise ValueError(
                    f"{path.name}: '{old}' is renamed to both '{renames[old]}' and '{new}'"
                )
            renames[old] = new

    goal_renames, content_renames = _resolve_renames(renames, content, goals)
    digest = hashlib.sha256(
        json.dumps(
            {
                "format": CATALOG_FORMAT,
                "content": content,
                "goals": goals,
                "goal_renames": goal_renames,
                "content_renames": content_renames,
            },
            sort_keys=True,
        ).encode()
    ).hexdigest()
    return Catalog(content, goals, goal_renames, content_renames, files, digest)


def _resolve_renames(
    renames: dict[str, str], content: list[dict], goals: list[dict]
) -> tuple[dict[str, str], dict[str, str]]:
    # `renames:` (top level of any catalog file) keeps player data attached when an id
    # changes. A goal id is data (`<content_id>:<variant>`, the key of manual checks and
    # completions), so renaming it in the YAML would silently drop the tick. Two shapes:
    #   old-dungeon: new-dungeon                    every goal of the content
    #   new-dungeon:old_variant: new-dungeon:clear  one goal
    # Chains resolve (a -> b, b -> c is a -> c), so renames can stay in the YAML for
    # good - once applied, they do nothing.
    content_ids = {c["id"] for c in content}
    goal_ids = {g["id"] for g in goals}

    def final(old: str) -> str:
        seen = [old]
        current = renames[old]
        while current in renames:
            if current in seen:
                raise ValueError(f"renames: cycle {' -> '.join([*seen, current])}")
            seen.append(current)
            current = renames[current]
        return current

    goal_renames: dict[str, str] = {}
    content_renames: dict[str, str] = {}
    for old in renames:
        new = final(old)
        is_goal = ":" in old
        if is_goal != (":" in new):
            raise ValueError(f"renames: '{old}' -> '{new}' mixes a goal id and a content id")
        known = goal_ids if is_goal else content_ids
        if old in known:
            raise ValueError(f"renames: '{old}' is still in the catalog")
        if new not in known:
            raise ValueError(f"renames: '{old}' -> '{new}', which isn't in the catalog")
        (goal_renames if is_goal else content_renames)[old] = new

    # A content rename carries its goals along, variant for variant (an explicit goal
    # rename wins)
    for old, new in content_renames.items():
        for goal in goals:
            if goal["content_id"] == new:
                goal_renames.setdefault(f"{old}:{goal['variant']}", goal["id"])
    return goal_renames, content_renames


_cached: tuple[Path, Catalog] | None = None
_cache_lock = threading.Lock()


def get_catalog() -> Catalog:
    global _cached
    content_dir = get_content_dir().resolve()
    with _cache_lock:
        if _cached is None or _cached[0] != content_dir:
            _cached = (content_dir, parse_catalog(content_dir))
        return _cached[1]


def stored_catalog_hash(db: Session) -> str | None:
    row = db.get(Meta, CATALOG_HASH_KEY)
    return row.value if row else None


def write_catalog(db: Session, catalog: Catalog) -> CatalogStats:
    # Upserts the catalog into one database. Rows removed from the YAML are logged, not
    # deleted, since completions may still point at them - unless `renames:` says where
    # they went, then their data moves and the old rows go.
    stats = CatalogStats(files=catalog.files)

    goals_by_content: dict[str, list[dict]] = {}
    for goal in catalog.goals:
        goals_by_content.setdefault(goal["content_id"], []).append(goal)

    for row in catalog.content:
        db.merge(Content(**row))
        # Flush per item so a parent row exists before its children
        db.flush()
        goals = goals_by_content.get(row["id"], [])
        for goal in goals:
            db.merge(Goal(**goal))
        stats.content += 1
        stats.goals += len(goals)

    db.flush()
    _apply_renames(db, catalog)

    seen_ids = {c["id"] for c in catalog.content}
    loaded_goal_ids = {g["id"] for g in catalog.goals}
    stats.orphaned_content = sorted(
        cid for (cid,) in db.query(Content.id).all() if cid not in seen_ids
    )
    stats.orphaned_goals = sorted(
        gid for (gid,) in db.query(Goal.id).all() if gid not in loaded_goal_ids
    )
    db.merge(Meta(key=CATALOG_HASH_KEY, value=catalog.hash))

    for cid in stats.orphaned_content:
        logger.warning("Content '%s' is in the DB but no longer in the catalog YAML", cid)
    for gid in stats.orphaned_goals:
        logger.warning("Goal '%s' is in the DB but no longer in the catalog YAML", gid)
    return stats


def _apply_renames(db: Session, catalog: Catalog) -> None:
    # Bulk updates go straight to SQL, so the session's cached rows are expired at the
    # end instead of kept in sync
    for old, new in catalog.goal_renames.items():
        if db.get(Goal, old) is None:
            continue  # applied before, or never in this file
        for model in (ManualCheck, Completion):
            if db.get(model, old) is None:
                continue
            if db.get(model, new) is None:
                db.query(model).filter(model.goal_id == old).update(
                    {model.goal_id: new}, synchronize_session=False
                )
            else:
                # Both have one: the current id's row wins. Completions don't care - the matcher
                # rebuilds them right after.
                db.query(model).filter(model.goal_id == old).delete(
                    synchronize_session=False
                )
        db.query(Completion).filter(Completion.implied_by == old).update(
            {Completion.implied_by: new}, synchronize_session=False
        )
        db.query(Goal).filter(Goal.id == old).delete(synchronize_session=False)
        db.expire_all()
        logger.info("Catalog rename: goal '%s' -> '%s'", old, new)

    for old, new in catalog.content_renames.items():
        if db.get(Content, old) is None:
            continue
        db.query(Expedition).filter(Expedition.content_id == old).update(
            {Expedition.content_id: new}, synchronize_session=False
        )
        db.query(Content).filter(Content.parent_id == old).update(
            {Content.parent_id: new}, synchronize_session=False
        )
        if db.query(Goal).filter(Goal.content_id == old).first() is None:
            db.query(Content).filter(Content.id == old).delete(synchronize_session=False)
        else:
            # A variant the new content doesn't have: its goal stays an orphan
            logger.warning(
                "Catalog rename: '%s' -> '%s' left goals behind (variants '%s' lacks)",
                old, new, new,
            )
        db.expire_all()
        logger.info("Catalog rename: content '%s' -> '%s'", old, new)


def load_catalog(content_dir: Path | None = None) -> CatalogStats:
    # Parses (or reuses) the catalog and writes it into the current user's database.
    # Startup goes through core/ready.py, which skips the write if nothing changed.
    catalog = parse_catalog(content_dir) if content_dir else get_catalog()
    with session_scope() as db:
        stats = write_catalog(db, catalog)

    logger.info(
        "Catalog loaded: %d files, %d content items, %d goals",
        stats.files, stats.content, stats.goals,
    )
    return stats
