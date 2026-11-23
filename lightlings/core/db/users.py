from __future__ import annotations

import re
import secrets
from pathlib import Path

from ..config import load_config
from .context import register_database

# Hosted mode: user id -> that user's database file. The id is generated here and
# checked here, so no input can ever reach a file path (no traversal, and no Bungie ids
# in file or backup names).

_USER_ID = re.compile(r"[0-9a-f]{32}")


class InvalidUserId(ValueError):
    pass


def new_user_id() -> str:
    return secrets.token_hex(16)


def users_dir() -> Path:
    return load_config().data_dir / "users"


def user_database_path(user_id: str) -> Path:
    if not isinstance(user_id, str) or not _USER_ID.fullmatch(user_id):
        raise InvalidUserId(f"Not a user id: {user_id!r}")
    return users_dir() / f"{user_id}.sqlite"


def shared_database_path() -> Path:
    return load_config().data_dir / "shared.sqlite"


def open_user_database(user_id: str) -> None:
    # Makes the user's file the one user_context(user_id) opens. Cheap and idempotent;
    # the file itself is created and migrated by ensure_ready.
    path = user_database_path(user_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    register_database(user_id, f"sqlite:///{path.resolve()}")
