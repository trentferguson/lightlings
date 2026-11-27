import os
import tempfile
from pathlib import Path

# Point the DB and logs at a throwaway dir. The app's lifespan (TestClient) reads
# LL_DB at startup, and setting it here also keeps a LL_DB
# from a local .env out.
_TMP = Path(tempfile.mkdtemp(prefix="lightlings-tests-"))
TEST_DB_URL = f"sqlite:///{_TMP / 'test.sqlite'}"
os.environ["LL_DB"] = TEST_DB_URL
os.environ["LL_LOG_DIR"] = str(_TMP / "logs")
# No background syncs hitting Bungie during tests
os.environ["LL_SYNC_INTERVAL_MINUTES"] = "0"
# Real expedition timing, even if a local .env turns on instant returns
os.environ["LL_INSTANT_EXPEDITIONS"] = "0"

import pytest  # noqa: E402

from lightlings.core.db import (  # noqa: E402
    LOCAL_USER,
    Base,
    get_engine,
    init_db,
    reset_db,
    use_local_database,
    user_context,
)
from lightlings.core.ready import forget_ready  # noqa: E402

REPO_CONTENT_DIR = Path(__file__).resolve().parent.parent / "content"


def _schema_snapshot() -> list[tuple]:
    # Every table and index as SQLite stores it, plus the migration revision
    with get_engine().connect() as conn:
        schema = conn.exec_driver_sql(
            "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
        ).fetchall()
        has_version = any(row[1] == "alembic_version" for row in schema)
        version = (
            conn.exec_driver_sql("SELECT version_num FROM alembic_version").fetchall()
            if has_version
            else []
        )
    return [tuple(row) for row in schema] + [("revision", *row) for row in version]


@pytest.fixture(scope="session")
def migrated_schema():
    # Real migrations, once: every test runs on the schema the server would build, not on
    # create_all(). Returns what that schema looks like, for fresh_db.
    use_local_database(TEST_DB_URL)
    with user_context(LOCAL_USER):
        # The next lines wipe the file, so make sure it's the throwaway one
        database = Path(get_engine().url.database or "")
        if database.parent != _TMP:
            pytest.exit(
                f"Refusing to run: the test engine points at {database}, not the "
                f"throwaway test database in {_TMP}.",
                returncode=3,
            )
        reset_db(get_engine())
        init_db()
        return _schema_snapshot()


@pytest.fixture(autouse=True)
def fresh_db(migrated_schema):
    # Empty tables for every test. Clearing rows is far cheaper than rebuilding the schema
    # ~270 times; ids still start at 1 because SQLite reuses rowids once a table is empty.
    # Each test runs as the local user, like the CLI does.
    use_local_database(TEST_DB_URL)
    # The catalog hash goes with the rows, so the next ensure_ready() rewrites it
    forget_ready()
    with user_context(LOCAL_USER):
        with get_engine().begin() as conn:
            for table in reversed(Base.metadata.sorted_tables):
                conn.execute(table.delete())
        yield
        _check_schema(migrated_schema)


def _check_schema(migrated_schema) -> None:
    # Clearing rows only works while the schema is intact. Checked in the teardown so the
    # test that broke it is the one that fails, not whichever runs next.
    if _schema_snapshot() != migrated_schema:
        reset_db(get_engine())
        init_db()
        pytest.fail(
            "This test left the shared test database's schema changed (tables or "
            "indexes dropped/altered, or alembic_version no longer at head). It has "
            "been rebuilt for the next test. Tests that change the schema should use "
            "their own database file under tmp_path.",
            pytrace=False,
        )


HOSTED_ENV = {
    "LL_MODE": "hosted",
    "LL_BUNGIE_API_KEY": "key",
    "LL_BUNGIE_CLIENT_ID": "1",
    "LL_BUNGIE_CLIENT_SECRET": "secret",
}


@pytest.fixture
def hosted(tmp_path, monkeypatch):
    # Hosted mode with its data (shared.sqlite, users/) in tmp_path
    from cryptography.fernet import Fernet

    from lightlings.core.config import reload_config

    monkeypatch.setenv("LL_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("LL_TOKEN_KEY", Fernet.generate_key().decode())
    for name, value in HOSTED_ENV.items():
        monkeypatch.setenv(name, value)
    yield reload_config()
    monkeypatch.undo()
    reload_config()


def link_account(tracking_started_at=None, membership_id=500):
    from datetime import timedelta

    from lightlings.core.db import BungieAccount, session_scope, utcnow
    from lightlings.core.db.account import save_account

    save_account(
        bungie_membership_id=1, membership_type=3, destiny_membership_id=membership_id,
        display_name="Tester#0001", access_token="t",
        access_expires_at=utcnow() + timedelta(hours=1),
        refresh_token=None, refresh_expires_at=None,
    )
    if tracking_started_at is not None:
        with session_scope() as db:
            db.get(BungieAccount, 1).tracking_started_at = tracking_started_at


def load_shipped_content(unlock_all=True):
    # Everything the server loads at startup, from the real content/ folder
    from lightlings.core.bond import load_bond_rules
    from lightlings.core.catalog import load_catalog
    from lightlings.core.companions import load_companions
    from lightlings.core.expeditions import load_expeditions
    from lightlings.core.trinkets import load_trinkets

    load_catalog(REPO_CONTENT_DIR)
    load_companions(REPO_CONTENT_DIR / "companions")
    load_bond_rules(REPO_CONTENT_DIR / "bond" / "bond.yaml")
    load_expeditions(REPO_CONTENT_DIR / "expeditions" / "expeditions.yaml")
    load_trinkets(REPO_CONTENT_DIR / "trinkets")
    if unlock_all:
        unlock_everyone()


def unlock_everyone():
    from lightlings.core.companions import get_companions

    for companion in get_companions():
        companion.unlock_level = 1


@pytest.fixture
def content_dir(tmp_path):
    # Writes YAML catalog files into a temp content dir
    def _write(**files: str) -> Path:
        for name, body in files.items():
            (tmp_path / f"{name}.yaml").write_text(body, encoding="utf-8")
        return tmp_path
    return _write
