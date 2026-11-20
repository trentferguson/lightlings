from alembic import context

from lightlings.core.db import models  # noqa: F401  (registers tables on Base.metadata)
from lightlings.core.db.base import Base

config = context.config

# No fileConfig() here: this runs inside the server, and Alembic's logging setup
# would replace the app's.

# The connection always comes from core/db/migrate.py, which sets it up for SQLite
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
    target_metadata=Base.metadata,
    # SQLite can't ALTER most things, so every change is a copy-and-swap of the table
    render_as_batch=True,
    compare_type=True,
    # Alembic assumes SQLite DDL can't be rolled back. It can, and migrate.py's
    # connection is set up so that it is.
    transactional_ddl=True,
    process_revision_directives=config.attributes.get("process_revision_directives"),
)

# The caller already opened the transaction, so this joins it instead of committing
# on its own - a failed upgrade rolls back as a whole
with context.begin_transaction():
    context.run_migrations()
