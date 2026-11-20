from __future__ import annotations

import logging
from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import MetaData
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, declarative_base, sessionmaker

from ..config.env import getenv
from .context import LOCAL_USER, current_engine, register_database
from .migrate import upgrade_to_head

logger = logging.getLogger(__name__)

DB_URL_ENV_VAR = "LL_DB"

DEFAULT_DB_PATH = Path("data/lightlings.sqlite")

# Every constraint and index gets a predictable name. SQLite leaves them unnamed
# otherwise, and a migration can't drop or change a constraint it can't name.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

Base = declarative_base(metadata=MetaData(naming_convention=NAMING_CONVENTION))


def utcnow() -> datetime:
    # Naive UTC. SQLite drops tzinfo on read, so storing aware datetimes would make
    # later comparisons fail with naive-vs-aware errors.
    return datetime.now(UTC).replace(tzinfo=None)


def default_database_url() -> str:
    # The self-host database: LL_DB (a full SQLAlchemy URL) if set, else a
    # local file. Read at startup, not import, so the CLI's --demo and the tests can
    # pick a file without racing the imports.
    env_url = getenv(DB_URL_ENV_VAR)
    if env_url:
        return env_url

    DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{DEFAULT_DB_PATH.resolve()}"


def use_local_database(url: str | None = None) -> str:
    url = url or default_database_url()
    register_database(LOCAL_USER, url)
    return url


# Not bound to an engine: each session binds to the current user's
_Session = sessionmaker(autoflush=False, expire_on_commit=False)


def get_engine() -> Engine:
    return current_engine()


def get_session() -> Session:
    return _Session(bind=current_engine())


@contextmanager
def session_scope() -> Generator[Session, None, None]:
    db = get_session()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def init_db() -> None:
    # Brings the current user's database to the newest schema (creating it on an empty
    # file). Raises PreMigrationDatabaseError for a file from before migrations.
    logger.debug("Ensuring database schema is up to date")
    upgrade_to_head(get_engine())
