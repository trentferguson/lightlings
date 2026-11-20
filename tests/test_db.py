import shutil
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Annotated

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi import APIRouter, FastAPI, Header
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, text

from lightlings.core import ready, scheduler
from lightlings.core.catalog import CATALOG_HASH_KEY, get_catalog
from lightlings.core.db import (
    LOCAL_USER,
    Base,
    Completion,
    Content,
    ManualCheck,
    Meta,
    NoUserContext,
    PreMigrationDatabaseError,
    UnknownUser,
    get_engine,
    register_database,
    session_scope,
    user_context,
)
from lightlings.core.db.account import save_account
from lightlings.core.db.base import utcnow
from lightlings.core.db.context import current_user_id
from lightlings.core.db.migrate import (
    MIGRATIONS_DIR,
    MigrationError,
    current_revision,
    head_revision,
    make_revision,
    reset_db,
    upgrade_to_head,
)
from lightlings.core.matcher import set_manual_check
from lightlings.web import deps
from lightlings.web.app import app

# Migration tests use their own files under tmp_path - never the shared test DB, whose
# schema the fresh_db fixture guards.


def _url(path: Path) -> str:
    return f"sqlite:///{path}"


def _query(path: Path, sql: str) -> list[tuple]:
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(sql).fetchall()


def _execute(path: Path, *statements: str) -> None:
    with closing(sqlite3.connect(path)) as conn:
        for sql in statements:
            conn.execute(sql)
        conn.commit()


def _schema(path: Path) -> list[tuple]:
    return _query(path, "SELECT type, name, sql FROM sqlite_master ORDER BY type, name")


def _tables(path: Path) -> set[str]:
    return {row[0] for row in _query(path, "SELECT name FROM sqlite_master WHERE type='table'")}


def _app_engine(path: Path):
    # Like the app's engine: foreign keys ON for every connection
    engine = create_engine(_url(path))

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _record) -> None:
        dbapi_conn.execute("PRAGMA foreign_keys=ON")

    return engine


@pytest.fixture
def migrations_copy(tmp_path):
    # A copy of the real migrations that a test can add a revision to
    target = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS_DIR, target, ignore=shutil.ignore_patterns("__pycache__"))

    def _add(body: str) -> Path:
        head = head_revision(MIGRATIONS_DIR)
        (target / "versions" / "9999_test.py").write_text(
            "import sqlalchemy as sa\n"
            "from alembic import op\n\n"
            f"revision = '9999'\ndown_revision = {head!r}\n"
            "branch_labels = None\ndepends_on = None\n\n\n"
            f"def upgrade():\n{body}\n",
            encoding="utf-8",
        )
        return target

    return _add


def test_models_match_the_migrations(tmp_path):
    # The safety net for "changed a model, forgot the migration". If this fails:
    #   python -m lightlings revision "what changed"
    db = tmp_path / "drift.sqlite"
    upgrade_to_head(_url(db))
    engine = create_engine(_url(db))
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"compare_type": True})
            diff = compare_metadata(context, Base.metadata)
    finally:
        engine.dispose()
    assert diff == [], f"models and migrations disagree: {diff}"


def test_upgrading_and_resetting_a_file(tmp_path):
    db = tmp_path / "new.sqlite"
    assert current_revision(_url(db)) is None
    upgrade_to_head(_url(db))
    assert current_revision(_url(db)) == head_revision()
    assert {t.name for t in Base.metadata.sorted_tables} <= _tables(db)
    before = _schema(db)
    upgrade_to_head(_url(db))
    assert _schema(db) == before  # again changes nothing

    # Batch mode can only drop or change what it can name
    sql = "\n".join(row[2] for row in before if row[2])
    for name in ("pk_goals", "fk_goals_content_id_content", "fk_completions_implied_by_goals",
                 "uq_bounty_claims_bounty_id_week_start", "uq_wish_claims_day_start_index",
                 "uq_expeditions_day_start_slot", "ix_activity_runs_period"):
        assert name in sql

    # reset_db really empties the file - drop_all() would leave alembic_version behind
    _execute(db, "CREATE TABLE leftover (id INTEGER PRIMARY KEY)")
    engine = _app_engine(db)
    try:
        reset_db(engine)
        assert _tables(db) == set()
        upgrade_to_head(engine)  # an engine works as well as a URL
    finally:
        engine.dispose()
    assert current_revision(_url(db)) == head_revision()
    assert "goals" in _tables(db) and "leftover" not in _tables(db)


def test_unsafe_databases_are_refused(tmp_path, migrations_copy):
    db = tmp_path / "old.sqlite"
    engine = create_engine(_url(db))
    Base.metadata.create_all(bind=engine)
    engine.dispose()
    before = _schema(db)
    with pytest.raises(PreMigrationDatabaseError, match="predates migrations"):
        upgrade_to_head(_url(db))
    assert _schema(db) == before and "alembic_version" not in _tables(db)  # not stamped

    with pytest.raises(MigrationError, match="in-memory"):
        upgrade_to_head("sqlite://")

    # `revision` writes nothing when the models already match
    target = migrations_copy("    pass")
    (target / "versions" / "9999_test.py").unlink()
    files = sorted(p.name for p in (target / "versions").glob("*.py"))
    assert make_revision("nothing changed", script_location=target) is None
    assert sorted(p.name for p in (target / "versions").glob("*.py")) == files


def test_a_failed_migration_leaves_the_file_as_it_was(tmp_path, migrations_copy):
    db = tmp_path / "fail.sqlite"
    upgrade_to_head(_url(db))
    _execute(
        db, "INSERT INTO preferences (key, value, updated_at) VALUES ('k', '{}', '2026-01-01')"
    )
    before = _schema(db)
    # DDL, then DML, then a crash: all of it has to come back out
    broken = migrations_copy(
        "    op.create_table('scratch', sa.Column('id', sa.Integer(), primary_key=True))\n"
        "    with op.batch_alter_table('preferences') as batch_op:\n"
        "        batch_op.add_column(sa.Column('extra', sa.String(), nullable=True))\n"
        "    op.execute(\"DELETE FROM preferences\")\n"
        "    raise RuntimeError('boom')"
    )
    with pytest.raises(RuntimeError, match="boom"):
        upgrade_to_head(_url(db), script_location=broken)
    assert _schema(db) == before
    assert current_revision(_url(db)) == head_revision()
    assert _query(db, "SELECT key FROM preferences") == [("k",)]

    # On a new file: not even alembic_version, so the next start gets a clean run
    new = tmp_path / "fail-new.sqlite"
    with pytest.raises(RuntimeError, match="boom"):
        upgrade_to_head(_url(new),
                        script_location=migrations_copy("    raise RuntimeError('boom')"))
    assert _tables(new) == set()

    # Foreign keys are off while migrating, so this INSERT succeeds - the check catches it
    orphan = migrations_copy(
        "    op.execute(\"INSERT INTO manual_checks (goal_id, checked_at) "
        "VALUES ('no-such-goal', '2026-01-01')\")"
    )
    with pytest.raises(MigrationError, match="broken foreign key"):
        upgrade_to_head(_url(db), script_location=orphan)
    assert _query(db, "SELECT * FROM manual_checks") == []
    assert current_revision(_url(db)) == head_revision()


def test_a_table_other_rows_point_at_can_be_rebuilt(tmp_path, migrations_copy):
    # Batch mode copies `goals` and drops the original. With foreign keys on, that fails
    # (or cascades) because of the manual_checks row pointing at it.
    db = tmp_path / "rebuild.sqlite"
    upgrade_to_head(_url(db))
    _execute(
        db,
        "INSERT INTO content (id, kind, name, sort_order, available) "
        "VALUES ('c', 'dungeon', 'C', 0, 1)",
        "INSERT INTO goals (id, content_id, variant, xp, sort_order, implies) "
        "VALUES ('c:solo', 'c', 'solo', 50, 0, '[]')",
        "INSERT INTO manual_checks (goal_id, checked_at) VALUES ('c:solo', '2026-01-01')",
    )
    rebuild = migrations_copy(
        "    with op.batch_alter_table('goals', recreate='always') as batch_op:\n"
        "        batch_op.add_column(sa.Column('note', sa.String(), nullable=True))"
    )
    upgrade_to_head(_url(db), script_location=rebuild)
    assert current_revision(_url(db)) == "9999"
    assert _query(db, "SELECT goal_id FROM manual_checks") == [("c:solo",)]
    assert _query(db, "SELECT id, note FROM goals") == [("c:solo", None)]


def test_ensure_ready(tmp_path, monkeypatch):
    # A new file is migrated and gets the catalog
    register_database("newcomer", f"sqlite:///{tmp_path / 'newcomer.sqlite'}")
    ready.ensure_ready("newcomer")
    with user_context("newcomer"):
        assert current_revision(get_engine()) == head_revision()
        assert "meta" in inspect(get_engine()).get_table_names()
        with session_scope() as db:
            assert db.query(Content).count() == len(get_catalog().content)
            assert db.get(Meta, CATALOG_HASH_KEY).value == get_catalog().hash
    assert ready.is_ready("newcomer")

    # A restart (rematch) with the same catalog leaves the rows alone...
    ready.ensure_ready(LOCAL_USER)
    with session_scope() as db:
        db.get(Content, "shattered-throne").name = "Edited by hand"
    ready.forget_ready()
    ready.ensure_ready(LOCAL_USER, rematch=True)
    with session_scope() as db:
        assert db.get(Content, "shattered-throne").name == "Edited by hand"
        # ...but a different catalog hash rewrites and rematches
        db.get(Meta, CATALOG_HASH_KEY).value = "an older catalog"
        db.add(ManualCheck(goal_id="shattered-throne:clear"))
    ready.forget_ready()
    ready.ensure_ready(LOCAL_USER)
    with session_scope() as db:
        assert db.get(Content, "shattered-throne").name == "The Shattered Throne"
        assert db.get(Completion, "shattered-throne:clear") is not None

    # Once ready it's a lookup; startup (rematch) always checks
    calls = []
    monkeypatch.setattr(ready, "init_db", lambda: calls.append("migrate"))
    ready.ensure_ready(LOCAL_USER)
    assert calls == []
    ready.ensure_ready(LOCAL_USER, rematch=True)
    assert calls == ["migrate"]

    # Content checks run against their own in-memory database, needing no user
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(ready.check_content).result()


def _outside_any_user(fn):
    # A fresh thread starts with an empty context, so conftest's LOCAL_USER doesn't leak in
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(fn).result()


def test_database_access_fails_closed_without_a_user(monkeypatch):
    def open_session():
        with session_scope():
            pass

    for fn in (get_engine, open_session):
        with pytest.raises(NoUserContext):
            _outside_any_user(fn)
    with pytest.raises(UnknownUser), user_context("nobody"):
        pass

    # APScheduler reuses threads: whatever one job set must be gone for the next
    monkeypatch.setattr(scheduler, "get_bungie_client", lambda: None)  # skips quickly
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(scheduler._run_scheduled_sync).result()
        for fn in (current_user_id, get_engine):
            with pytest.raises(NoUserContext):
                pool.submit(fn).result()

    # A router someone forgot to wire up: a 500, not the local user's data. Called from a
    # clean thread, since TestClient copies the caller's context into the app.
    router = APIRouter()

    @router.get("/leaky")
    def leaky() -> dict:
        with session_scope() as db:
            return {"one": db.execute(text("SELECT 1")).scalar()}

    bare = FastAPI()
    bare.include_router(router)
    client = TestClient(bare, raise_server_exceptions=False)
    assert _outside_any_user(lambda: client.get("/leaky").status_code) == 500

    # ...which is why every real route gets one (the include_router() wiring in web/app.py)
    allowed = {deps.user_database, deps.local_database}

    def dependency_calls(dependant):
        for sub in dependant.dependencies:
            yield sub.call
            yield from dependency_calls(sub)

    for route in app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api"):
            assert allowed & set(dependency_calls(route.dependant)), route.path


def test_concurrent_requests_never_see_another_users_data(tmp_path):
    users = {"alice": (1, "Alice#0001", "shattered-throne:solo_flawless"),
             "bob": (2, "Bob#0002", "pit-of-heresy:clear")}
    for user_id, (member_id, name, goal) in users.items():
        register_database(user_id, f"sqlite:///{tmp_path / f'{user_id}.sqlite'}")
        ready.ensure_ready(user_id)
        with user_context(user_id):
            save_account(
                bungie_membership_id=member_id, membership_type=3,
                destiny_membership_id=member_id + 100, display_name=name,
                access_token="t", access_expires_at=utcnow(),
                refresh_token=None, refresh_expires_at=None,
            )
            set_manual_check(goal, True)

    # Stand in for hosted sign-in: the header says who you are
    def by_header(x_user: Annotated[str, Header()]) -> str:
        return x_user

    def fetch(user_id):
        body = client.get("/api/summary", headers={"x-user": user_id}).json()
        return user_id, (body["account_name"], body["level"]["total_xp"])

    app.dependency_overrides[deps.authenticate] = by_header
    try:
        with TestClient(app) as client:
            expected = dict(fetch(user_id) for user_id in users)
            assert expected["alice"] != expected["bob"]
            assert expected["alice"][0] == "Alice#0001"
            with ThreadPoolExecutor(max_workers=10) as pool:
                results = list(pool.map(fetch, ["alice", "bob"] * 25))
    finally:
        app.dependency_overrides.clear()
    assert len(results) == 50
    assert all(seen == expected[user_id] for user_id, seen in results)

    # Self-host requests get the local user, and the test's own context is untouched
    with TestClient(app) as client:
        assert client.get("/api/summary").status_code == 200
    assert current_user_id() == LOCAL_USER


def test_env_vars_from_before_the_rename_still_work(monkeypatch):
    from lightlings.core.config.env import getenv

    monkeypatch.delenv("LL_DB")  # conftest sets the new name; the test is about the old one
    monkeypatch.delenv("LL_TIMEZONE", raising=False)
    monkeypatch.setenv("DST_TIMEZONE", "America/Chicago")
    monkeypatch.setenv("DESTINY_TRACKER_DB", "sqlite:///old.sqlite")
    assert getenv("LL_TIMEZONE") == "America/Chicago"
    assert getenv("LL_DB") == "sqlite:///old.sqlite"
    monkeypatch.setenv("LL_TIMEZONE", "Europe/London")  # the new name wins
    assert getenv("LL_TIMEZONE") == "Europe/London"
