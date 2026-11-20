from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

# Variables from before the rename (DST_*, DESTINY_TRACKER_*) still work, with a warning, so
# an old .env or container config doesn't silently lose auth or its database path
_OLD_NAMES = {
    "LL_DB": "DESTINY_TRACKER_DB",
    "LL_LOG_DIR": "DESTINY_TRACKER_LOG_DIR",
    "LL_CONTENT_DIR": "DESTINY_TRACKER_CONTENT_DIR",
}
_warned: set[str] = set()


def old_name(name: str) -> str | None:
    if name in _OLD_NAMES:
        return _OLD_NAMES[name]
    if name.startswith("LL_"):
        return "DST_" + name.removeprefix("LL_")
    return None


def getenv(name: str) -> str | None:
    value = os.environ.get(name)
    if value is not None:
        return value
    old = old_name(name)
    value = os.environ.get(old) if old else None
    if value is not None and old not in _warned:
        _warned.add(old)
        logger.warning("%s is the old name for %s - rename it in your .env / container config",
                       old, name)
    return value
