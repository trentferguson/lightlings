from __future__ import annotations

import logging
from functools import cache

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from ..config import load_config

logger = logging.getLogger(__name__)

# Bungie tokens at rest (docs/hosting-review.md S3). LL_TOKEN_KEY is a comma-separated
# list of Fernet keys: the first encrypts, any of them decrypts, so rotating is "add the
# new key first, wait a day, drop the old one". The key lives in the host's secret
# store, never on the data volume, so a stolen file or backup alone is useless.

PREFIX = "enc:v1:"


@cache
def _fernet(token_key: str) -> MultiFernet:
    return MultiFernet([Fernet(k.strip()) for k in token_key.split(",") if k.strip()])


def _current() -> MultiFernet | None:
    # None = no key: self-host may store plaintext (hosted refuses to start without one)
    token_key = load_config().token_key
    return _fernet(token_key) if token_key else None


def encrypt(value: str) -> str:
    fernet = _current()
    if fernet is None:
        return value
    return PREFIX + fernet.encrypt(value.encode()).decode()


def decrypt(value: str) -> str | None:
    # Plaintext passes through, so files from before encryption keep working until the
    # next token write encrypts them. None = can't be read (key lost or rotated out):
    # the player signs in again, nothing else is lost.
    if not value.startswith(PREFIX):
        return value
    fernet = _current()
    if fernet is None:
        logger.warning("A Bungie token is encrypted but LL_TOKEN_KEY isn't set")
        return None
    try:
        return fernet.decrypt(value.removeprefix(PREFIX).encode()).decode()
    except InvalidToken:
        logger.warning("A Bungie token can't be decrypted with any LL_TOKEN_KEY key")
        return None


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(value)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt(value)
