from __future__ import annotations

import threading
from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, MetaData, String, Text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Mapped, Session, declarative_base, mapped_column, sessionmaker

from .base import NAMING_CONVENTION, utcnow
from .context import make_engine
from .migrate import SHARED_MIGRATIONS_DIR, upgrade_to_head

# Hosted mode's shared.sqlite: who the users are and how they're signed in. Everything
# about a player's game lives in their own file (users/<id>.sqlite); this one stays
# small and rarely written. Self-host has no shared database.

SharedBase = declarative_base(metadata=MetaData(naming_convention=NAMING_CONVENTION))


class User(SharedBase):
    __tablename__ = "users"

    # Server-generated (core/db/users.py), never derived from input: it names the file
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # The Bungie.net account, not the Destiny membership: that one changes with
    # cross-save, and must never pick (or wipe) a file
    bungie_membership_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    display_name: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    # Last authenticated request; drives sync tiers and inactive-account deletion
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    # Set first when deleting, so auth and the scheduler stop touching the file
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # A migration failed on their file: they get "maintenance", everyone else is fine
    schema_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Background sync bookkeeping lives here, so deciding who's due never opens a file.
    # NULL = due now (a new sign-in).
    next_sync_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    # Bungie refused their tokens: no background syncs until they sign in again
    reauth_required_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class AppSession(SharedBase):
    __tablename__ = "sessions"

    # SHA-256 of the token: a leaked database or backup can't be replayed
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    last_used_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class AuthState(SharedBase):
    # A sign-in in progress: the OAuth state sent to Bungie, tied to the app's challenge
    __tablename__ = "auth_states"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    challenge: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


class LoginCode(SharedBase):
    # Handed to the app by deep link after Bungie's callback; worthless without the
    # verifier that only the app holds
    __tablename__ = "login_codes"

    code_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    challenge: Mapped[str] = mapped_column(String(64), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)


_engine: Engine | None = None
_guard = threading.Lock()
_Session = sessionmaker(autoflush=False, expire_on_commit=False)


class NoSharedDatabase(RuntimeError):
    pass


def use_shared_database(url: str) -> Engine:
    # Hosted startup: migrate shared.sqlite to head and make it the one shared engine
    global _engine
    upgrade_to_head(url, script_location=SHARED_MIGRATIONS_DIR)
    engine = make_engine(url)
    with _guard:
        old, _engine = _engine, engine
    if old is not None:
        old.dispose()
    return engine


def shared_engine() -> Engine:
    if _engine is None:
        raise NoSharedDatabase("No shared database: hosted mode opens it at startup")
    return _engine


@contextmanager
def shared_session_scope() -> Generator[Session, None, None]:
    db = _Session(bind=shared_engine())
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
