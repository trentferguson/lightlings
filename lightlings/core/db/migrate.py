from __future__ import annotations

import logging
import tempfile
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import MetaData, create_engine, event, inspect
from sqlalchemy.engine import URL, Connection, Engine, make_url
from sqlalchemy.pool import NullPool

logger = logging.getLogger(__name__)

# Migrations ship inside the package: the Docker image copies only
# lightlings/ and content/, so nothing here can rely on a repo-root file.
MIGRATIONS_DIR = Path(__file__).parent / "migrations"
# Hosted mode's shared.sqlite (users, sessions) has its own, separate history
SHARED_MIGRATIONS_DIR = Path(__file__).parent / "shared_migrations"

VERSION_TABLE = "alembic_version"


class _QuietStartup(logging.Filter):
    # Alembic logs these two lines every time it looks at a database (every start and
    # CLI command). "Running upgrade ..." still gets through.
    def filter(self, record: logging.LogRecord) -> bool:
        return not record.getMessage().startswith(("Context impl", "Will assume"))


logging.getLogger("alembic.runtime.migration").addFilter(_QuietStartup())


class PreMigrationDatabaseError(RuntimeError):
    # Has tables but no alembic_version: made by the old create_all code, so it can't be
    # trusted to match any revision
    pass


class MigrationError(RuntimeError):
    pass


def _config(script_location: Path | str) -> Config:
    # Built in code, no alembic.ini: the runtime has to work from the package alone
    cfg = Config()
    cfg.set_main_option("script_location", str(script_location).replace("%", "%%"))
    cfg.set_main_option("file_template", "%%(rev)s_%%(slug)s")
    return cfg


def _to_url(target: Engine | URL | str) -> URL:
    url = target.url if isinstance(target, Engine) else make_url(target)
    if url.get_backend_name() == "sqlite" and url.database in (None, "", ":memory:"):
        # Migrations run on their own connection, and a second connection to an in-memory
        # database is a different, empty database
        raise MigrationError("Can't migrate an in-memory SQLite database; use a file.")
    return url


def _migration_engine(url: URL) -> Engine:
    # Migrations get their own engine instead of the app's, because the app turns foreign
    # keys ON for every connection and batch mode (copy the table, drop the original)
    # breaks on rows pointing at it.
    engine = create_engine(url, poolclass=NullPool)
    if engine.dialect.name != "sqlite":
        return engine

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_conn, _record) -> None:
        # Take transaction control away from the sqlite3 driver: by default it doesn't BEGIN
        # before DDL, so each CREATE/ALTER commits on its own and a migration that fails
        # halfway can't be rolled back.
        dbapi_conn.isolation_level = None
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA busy_timeout=5000")
        # Has to happen here, outside a transaction: SQLite ignores it inside one
        cursor.execute("PRAGMA foreign_keys=OFF")
        cursor.close()

    @event.listens_for(engine, "begin")
    def _on_begin(conn) -> None:
        # ...and send the BEGIN ourselves (SQLAlchemy's documented workaround). IMMEDIATE
        # takes the write lock up front rather than partway through.
        conn.exec_driver_sql("BEGIN IMMEDIATE")

    return engine


def _refuse_pre_migration(conn: Connection) -> None:
    tables = set(inspect(conn).get_table_names())
    if tables and VERSION_TABLE not in tables:
        raise PreMigrationDatabaseError(
            f"{conn.engine.url.database or conn.engine.url}: this database predates "
            "migrations: move it aside and start fresh (then link your account and "
            "sync again)."
        )


def _check_foreign_keys(conn: Connection) -> None:
    if conn.dialect.name != "sqlite":
        return
    # Foreign keys were off during the upgrade, so a migration could have left rows
    # pointing at nothing. Raising here rolls it all back.
    rows = conn.exec_driver_sql("PRAGMA foreign_key_check").fetchall()
    if rows:
        shown = ", ".join(f"{r[0]} rowid {r[1]} -> {r[2]}" for r in rows[:5])
        raise MigrationError(
            f"Migration left {len(rows)} broken foreign key(s), rolled back: {shown}"
        )


def head_revision(script_location: Path | str = MIGRATIONS_DIR) -> str | None:
    return ScriptDirectory.from_config(_config(script_location)).get_current_head()


def current_revision(target: Engine | URL | str) -> str | None:
    # None = no alembic_version yet (an empty file, or a pre-migration one)
    engine = _migration_engine(_to_url(target))
    try:
        with engine.connect() as conn:
            return MigrationContext.configure(conn).get_current_revision()
    finally:
        engine.dispose()


def upgrade_to_head(
    target: Engine | URL | str, *, script_location: Path | str = MIGRATIONS_DIR
) -> None:
    # Takes any engine or URL, not just the app's (hosted mode will call it once per
    # user file). `script_location` is only overridden by tests.
    engine = _migration_engine(_to_url(target))
    try:
        # One transaction for the whole upgrade, checks included: the file either reaches
        # head intact or is left exactly as it was
        with engine.begin() as conn:
            _refuse_pre_migration(conn)
            cfg = _config(script_location)
            cfg.attributes["connection"] = conn
            command.upgrade(cfg, "head")
            _check_foreign_keys(conn)
    finally:
        engine.dispose()


def run_migrations_env(target_metadata: MetaData) -> None:
    # The body of every migrations tree's env.py
    from alembic import context

    config = context.config
    # No fileConfig() here: this runs inside the server, and Alembic's logging setup
    # would replace the app's.

    # The connection always comes from upgrade_to_head / make_revision, set up for SQLite
    # (foreign keys off, real transactions). Opening one here would skip that and mean
    # guessing which database file to touch.
    connection = config.attributes.get("connection")
    if connection is None:
        raise RuntimeError(
            "Migrations run through the app, not the alembic CLI: they apply on startup "
            "(init_db), and `python -m lightlings revision \"message\"` writes "
            "a new one."
        )

    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # SQLite can't ALTER most things, so every change is a copy-and-swap of the table
        render_as_batch=True,
        compare_type=True,
        # Alembic assumes SQLite DDL can't be rolled back. It can, and this connection is
        # set up so that it is.
        transactional_ddl=True,
        process_revision_directives=config.attributes.get("process_revision_directives"),
    )

    # The caller already opened the transaction, so this joins it instead of committing
    # on its own - a failed upgrade rolls back as a whole
    with context.begin_transaction():
        context.run_migrations()


def reset_db(engine: Engine) -> None:
    # Drops every table in the file, not just the ones the models know: drop_all() would
    # leave alembic_version behind, and the next upgrade would think an empty database
    # is already at head.
    found = MetaData()
    with engine.begin() as conn:
        found.reflect(bind=conn)
        found.drop_all(bind=conn)


def make_revision(
    message: str, *, script_location: Path | str = MIGRATIONS_DIR
) -> Path | None:
    # Autogenerates the next migration by comparing the models with a throwaway database
    # migrated to head, so the real one is never opened. Returns the new file, or None
    # when the models and migrations already agree.
    cfg = _config(script_location)
    revisions = list(ScriptDirectory.from_config(cfg).walk_revisions())
    rev_id = f"{len(revisions) + 1:04d}"
    found_changes = False

    def _skip_empty(_context, _revision, directives) -> None:
        nonlocal found_changes
        if directives[0].upgrade_ops.is_empty():
            # Emptying the list tells Alembic not to write a file
            directives[:] = []
        else:
            found_changes = True

    with tempfile.TemporaryDirectory(prefix="lightlings-revision-") as tmp:
        url = make_url(f"sqlite:///{Path(tmp) / 'head.sqlite'}")
        upgrade_to_head(url, script_location=script_location)
        engine = _migration_engine(url)
        try:
            with engine.connect() as conn:
                cfg.attributes["connection"] = conn
                cfg.attributes["process_revision_directives"] = _skip_empty
                script = command.revision(
                    cfg, message=message, autogenerate=True, rev_id=rev_id
                )
        finally:
            engine.dispose()

    if not found_changes or script is None:
        return None
    return Path(script.path)

