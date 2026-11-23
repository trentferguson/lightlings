from __future__ import annotations

import threading
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, Engine, make_url
from sqlalchemy.pool import NullPool

# Which user's database the current code is working on. Every session, engine and
# helper that touches player data finds its file through here.
#
# Fails closed: there's no default, so code running without a user (a route that
# forgot the dependency, a job on a reused thread) raises NoUserContext instead of
# quietly reading some default file. Self-host uses the same mechanism with one
# fixed user, so those bugs can't hide in the mode tested most.

# The one user of a self-hosted server
LOCAL_USER = "local"

_current_user: ContextVar[str] = ContextVar("lightlings_current_user")

_databases: dict[str, URL] = {}
_engines: dict[str, Engine] = {}
_guard = threading.Lock()


class NoUserContext(RuntimeError):
    pass


class UnknownUser(LookupError):
    pass


@contextmanager
def user_context(user_id: str) -> Iterator[str]:
    # The only way to set the current user. Always resets, so nothing set here leaks
    # onto the next job a pooled thread runs.
    if user_id not in _databases:
        raise UnknownUser(f"No database registered for user '{user_id}'")
    token = _current_user.set(user_id)
    try:
        yield user_id
    finally:
        _current_user.reset(token)


def current_user_id() -> str:
    try:
        return _current_user.get()
    except LookupError:
        raise NoUserContext(
            "No user context: database access must run inside user_context() "
            "(the web dependency, the scheduler job and the CLI each set one)."
        ) from None


def register_database(user_id: str, url: URL | str) -> None:
    # Self-host registers its one file at startup. Hosted mode will build the path from
    # the user id instead.
    url = make_url(url)
    with _guard:
        if _databases.get(user_id) == url:
            return
        _databases[user_id] = url
        old = _engines.pop(user_id, None)
    if old is not None:
        old.dispose()


def forget_database(user_id: str) -> None:
    # Account deletion: drop the registration and the cached engine, so nothing in this
    # process can open (and so re-create) the file again
    with _guard:
        _databases.pop(user_id, None)
        engine = _engines.pop(user_id, None)
    if engine is not None:
        engine.dispose()


def database_url(user_id: str) -> URL:
    try:
        return _databases[user_id]
    except KeyError:
        raise UnknownUser(f"No database registered for user '{user_id}'") from None


def engine_for(user_id: str) -> Engine:
    with _guard:
        engine = _engines.get(user_id)
        if engine is None:
            engine = make_engine(database_url(user_id))
            _engines[user_id] = engine
        return engine


def current_engine() -> Engine:
    return engine_for(current_user_id())


def make_engine(url: URL | str) -> Engine:
    # NullPool: a cached engine holds no open connections, so one per user costs no file
    # handles (a pooled SQLite engine keeps several open, and a thousand users' worth
    # would pass the usual open-file limit).
    engine = create_engine(make_url(url), poolclass=NullPool)
    if engine.dialect.name == "sqlite":
        # Registered per engine, inside the factory, so no file can end up running without
        # WAL or foreign keys
        event.listen(engine, "connect", _set_sqlite_pragmas)
    return engine


def _set_sqlite_pragmas(dbapi_conn, _record) -> None:
    cursor = dbapi_conn.cursor()
    # WAL + busy timeout let the background sync write while the API reads
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()
