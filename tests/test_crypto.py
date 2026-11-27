from datetime import timedelta

import pytest
from cryptography.fernet import Fernet

from lightlings.core.bungie_auth import DbTokenStore
from lightlings.core.config import reload_config
from lightlings.core.db import get_engine, utcnow
from lightlings.core.db.account import get_account, update_tokens
from lightlings.core.db.crypto import PREFIX
from tests.conftest import link_account

KEY_A = Fernet.generate_key().decode()
KEY_B = Fernet.generate_key().decode()


@pytest.fixture
def token_key(monkeypatch):
    def _set(value: str | None) -> None:
        if value is None:
            monkeypatch.delenv("LL_TOKEN_KEY", raising=False)
        else:
            monkeypatch.setenv("LL_TOKEN_KEY", value)
        reload_config()

    yield _set
    monkeypatch.undo()
    reload_config()


def _stored() -> tuple[str, str | None]:
    with get_engine().connect() as conn:
        return conn.exec_driver_sql(
            "SELECT access_token, refresh_token FROM bungie_account"
        ).one()


def _write_tokens(access: str, refresh: str | None = "refresh-secret") -> None:
    update_tokens(access_token=access, access_expires_at=utcnow() + timedelta(hours=1),
                  refresh_token=refresh, refresh_expires_at=utcnow() + timedelta(days=90))


def test_tokens_are_encrypted_at_rest_when_a_key_is_set(token_key):
    token_key(None)
    link_account()
    _write_tokens("access-secret")
    assert _stored() == ("access-secret", "refresh-secret")  # self-host, no key

    token_key(KEY_A)
    # Plaintext from before the key still reads, until the next write encrypts it
    assert DbTokenStore().load().access_token == "access-secret"
    _write_tokens("access-secret-2")
    access, refresh = _stored()
    assert access.startswith(PREFIX) and refresh.startswith(PREFIX)
    assert "secret" not in access + refresh
    tokens = DbTokenStore().load()
    assert (tokens.access_token, tokens.refresh_token) == ("access-secret-2", "refresh-secret")

    _write_tokens("access-secret-3", refresh=None)
    assert _stored()[1] is None
    assert DbTokenStore().load().refresh_token is None


def test_key_rotation_and_a_lost_key(token_key):
    token_key(KEY_A)
    link_account()
    _write_tokens("old-key-token")

    # Rotation step 1: new key first, old one still decrypts; writes switch to the new one
    token_key(f"{KEY_B}, {KEY_A}")
    assert DbTokenStore().load().access_token == "old-key-token"
    _write_tokens("new-key-token")
    token_key(KEY_B)  # step 2: old key dropped
    assert DbTokenStore().load().access_token == "new-key-token"

    # A lost key means signing in again, nothing more: the account row still loads
    token_key(KEY_A)
    assert DbTokenStore().load() is None
    assert get_account().display_name == "Tester#0001"
    token_key(None)
    assert DbTokenStore().load() is None
