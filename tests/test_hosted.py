from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from lightlings.core import ready, sessions
from lightlings.core.config import reload_config
from lightlings.core.db import user_context, utcnow
from lightlings.core.db.account import save_account
from lightlings.core.db.migrate import SHARED_MIGRATIONS_DIR, upgrade_to_head
from lightlings.core.db.shared import AppSession, SharedBase, User, shared_session_scope
from lightlings.core.db.users import (
    InvalidUserId,
    new_user_id,
    open_user_database,
    user_database_path,
)
from lightlings.core.matcher import set_manual_check
from lightlings.web.app import StartupError, create_app


def _add_user(member_id: int, name: str) -> str:
    user_id = new_user_id()
    with shared_session_scope() as db:
        db.add(User(id=user_id, bungie_membership_id=member_id, display_name=name))
    return user_id


def test_hosted_refuses_to_start_half_configured(hosted, monkeypatch):
    assert hosted.startup_problems() == []
    for name in ("LL_BUNGIE_CLIENT_SECRET", "LL_TOKEN_KEY"):
        monkeypatch.delenv(name)
    monkeypatch.setenv("LL_INSTANT_EXPEDITIONS", "1")
    problems = reload_config().startup_problems()
    assert len(problems) == 3
    assert any("LL_TOKEN_KEY" in p for p in problems)
    monkeypatch.setenv("LL_TOKEN_KEY", "not-a-fernet-key")
    assert any("Fernet" in p for p in reload_config().startup_problems())
    monkeypatch.delenv("LL_TOKEN_KEY")

    with pytest.raises(StartupError, match="LL_TOKEN_KEY"):
        create_app()

    monkeypatch.setenv("LL_MODE", "selfhost")
    assert reload_config().startup_problems() == []
    monkeypatch.setenv("LL_MODE", "cloud")
    with pytest.raises(ValueError, match="LL_MODE"):
        reload_config()


def test_user_ids_are_the_only_way_to_a_file(hosted, tmp_path):
    user_id = new_user_id()
    assert user_database_path(user_id) == tmp_path / "users" / f"{user_id}.sqlite"
    assert new_user_id() != user_id
    for bad in ("../" + user_id[3:], "local", user_id.upper(), user_id + "0",
                user_id[:-1] + "\n", 12345, None):
        with pytest.raises(InvalidUserId):
            user_database_path(bad)


def test_shared_models_match_the_migrations(tmp_path):
    # Same safety net as test_db's, for shared.sqlite. If this fails:
    #   python -m lightlings revision --shared "what changed"
    url = f"sqlite:///{tmp_path / 'shared.sqlite'}"
    upgrade_to_head(url, script_location=SHARED_MIGRATIONS_DIR)
    engine = create_engine(url)
    try:
        with engine.connect() as conn:
            context = MigrationContext.configure(conn, opts={"compare_type": True})
            diff = compare_metadata(context, SharedBase.metadata)
    finally:
        engine.dispose()
    assert diff == [], f"shared models and migrations disagree: {diff}"


def test_sessions_slide_expire_and_end(hosted):
    with TestClient(create_app()):  # opens shared.sqlite
        user_id = _add_user(1, "Alice#0001")
        start = utcnow()
        token = sessions.create_session(user_id, now=start)

        with shared_session_scope() as db:
            stored = db.get(AppSession, sessions.hash_token(token))
            assert stored is not None and stored.token_hash != token
        assert sessions.resolve_session(token, now=start) == user_id
        assert sessions.resolve_session("not-a-token") is None
        assert sessions.resolve_session("") is None

        # Used within the hour: nothing written; after it, the expiry slides
        sessions.resolve_session(token, now=start + timedelta(minutes=30))
        with shared_session_scope() as db:
            assert db.get(AppSession, sessions.hash_token(token)).last_used_at == start
        later = start + timedelta(days=60)
        assert sessions.resolve_session(token, now=later) == user_id
        with shared_session_scope() as db:
            row = db.get(AppSession, sessions.hash_token(token))
            assert row.expires_at == later + sessions.SESSION_LIFETIME
            assert db.get(User, user_id).last_seen_at == later

        # 90 days unused: gone for good
        assert sessions.resolve_session(token, now=later + timedelta(days=91)) is None
        assert sessions.resolve_session(token, now=later) is None

        # A deleted account's sessions stop working even before they're removed
        token = sessions.create_session(user_id)
        with shared_session_scope() as db:
            db.get(User, user_id).deleted_at = utcnow()
        assert sessions.resolve_session(token) is None
        with shared_session_scope() as db:
            db.get(User, user_id).deleted_at = None

        one, two = sessions.create_session(user_id), sessions.create_session(user_id)
        sessions.end_session(one)
        assert sessions.resolve_session(one) is None
        assert sessions.resolve_session(two) == user_id
        sessions.end_all_sessions(user_id)
        assert sessions.resolve_session(two) is None


def test_hosted_requests_only_ever_see_their_own_user(hosted, tmp_path):
    app = create_app()
    with TestClient(app) as client:
        users = {}
        for member_id, name, goal in ((1, "Alice#0001", "shattered-throne:solo_flawless"),
                                      (2, "Bob#0002", "pit-of-heresy:clear")):
            user_id = _add_user(member_id, name)
            open_user_database(user_id)
            ready.ensure_ready(user_id)
            with user_context(user_id):
                save_account(
                    bungie_membership_id=member_id, membership_type=3,
                    destiny_membership_id=member_id + 100, display_name=name,
                    access_token="t", access_expires_at=utcnow(),
                    refresh_token=None, refresh_expires_at=None,
                )
                set_manual_check(goal, True)
            users[name] = sessions.create_session(user_id)
        def fetch(name):
            body = client.get("/api/summary",
                              headers={"Authorization": f"Bearer {users[name]}"}).json()
            return name, (body["account_name"], body["level"]["total_xp"])

        expected = dict(fetch(name) for name in users)
        assert expected["Alice#0001"][0] == "Alice#0001"
        assert expected["Alice#0001"] != expected["Bob#0002"]
        with ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(fetch, list(users) * 25))
        assert len(results) == 50
        assert all(seen == expected[name] for name, seen in results)

        # A brand-new user's file is created and migrated by their first request
        newcomer = _add_user(3, "Cayde#0006")
        token = sessions.create_session(newcomer)
        assert not user_database_path(newcomer).exists()
        response = client.get("/api/summary", headers={"Authorization": f"Bearer {token}"})
        assert response.status_code == 200
        assert user_database_path(newcomer).exists()
        assert len(list((tmp_path / "users").glob("*.sqlite"))) == 3

        # No session, or a made-up one: not signed in
        assert client.get("/api/summary").status_code == 401
        assert client.get("/api/summary",
                          headers={"Authorization": "Bearer nope"}).status_code == 401

        # Health reads no user's file; Swagger isn't served
        response = client.get("/api/health")
        health = response.json()
        assert response.status_code == 200
        assert health["mode"] == "hosted"
        assert health["components"]["database"] == {"ok": True, "error": None,
                                                    "details": None}
        assert client.get("/docs").status_code == 404
        assert client.get("/openapi.json").status_code == 404


def test_hosted_health_fails_loudly_so_a_bad_deploy_rolls_back(hosted, monkeypatch):
    from lightlings.web.routers import health

    monkeypatch.setattr(health, "_check_shared_database",
                        lambda: health.HealthComponent(ok=False, error="database error"))
    with TestClient(create_app()) as client:
        response = client.get("/api/health")
        assert response.status_code == 503
        assert response.json()["ok"] is False
        assert response.json()["mode"] == "hosted"


def test_hosted_logs_say_whose_work_it_was():
    import logging

    from lightlings.core.logging_config import _UserTag

    record = logging.LogRecord("x", logging.INFO, "", 0, "hello", (), None)
    with user_context("local"):
        assert _UserTag().filter(record) and record.user == "local"
    # A fresh thread has no user (tests otherwise run as the local one)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(_UserTag().filter, record).result()
    assert record.user == "-"
