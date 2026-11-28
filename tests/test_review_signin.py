import pytest
from fastapi.testclient import TestClient

from lightlings.core import hosted_sync
from lightlings.core.config import reload_config
from lightlings.core.db import user_context
from lightlings.core.db.shared import User, shared_session_scope
from lightlings.core.demo import DEMO_MEMBERSHIP_ID, DemoError, seed_review_account
from lightlings.web.app import create_app

from .test_account_deletion import _wait_until_gone
from .test_signin import _sign_in, _summary, bungie  # noqa: F401 (fixture)

CODE = "review-code-0123456789-abcdef"


@pytest.fixture
def client(bungie, monkeypatch):  # noqa: F811
    monkeypatch.setenv("LL_REVIEW_CODE", CODE)
    reload_config()
    with TestClient(create_app(), follow_redirects=False) as client:
        yield client


def _review(client, code=CODE):
    return client.post("/auth/review", json={"code": code})


def _review_user():
    with shared_session_scope() as db:
        return db.query(User).filter_by(bungie_membership_id=DEMO_MEMBERSHIP_ID).one_or_none()


def test_the_review_code_signs_into_a_seeded_demo_account(client):
    response = _review(client, f"  {CODE}\n")  # pasted with whitespace
    assert response.status_code == 200, response.json()
    token = response.json()["token"]
    summary = _summary(client, token).json()
    assert summary["account_name"] == "Demo Guardian#0000"
    assert summary["level"]["level"] > 1

    # Sync has nothing to fetch, so the last run stands in instead of an error
    sync = client.post("/api/sync", headers={"Authorization": f"Bearer {token}"})
    assert sync.status_code == 200
    assert sync.json()["started"] is False

    # A second reviewer shares the same account, without reseeding over the first
    user = _review_user()
    second = _review(client).json()["token"]
    assert second != token
    assert _review_user().id == user.id
    assert _summary(client, token).status_code == 200


def test_wrong_or_missing_codes(client, monkeypatch):
    response = _review(client, "nope")
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "wrong_code"
    assert _review_user() is None

    monkeypatch.delenv("LL_REVIEW_CODE")
    reload_config()
    assert _review(client).status_code == 404


def test_review_codes_must_be_long(hosted, monkeypatch):
    monkeypatch.setenv("LL_REVIEW_CODE", "short")
    assert any("LL_REVIEW_CODE" in p for p in reload_config().startup_problems())


def test_deleting_the_review_account_starts_it_fresh(client):
    token = _review(client).json()["token"]
    first = _review_user().id
    headers = {"Authorization": f"Bearer {token}"}
    assert client.delete("/auth/account", headers=headers).status_code == 204
    _wait_until_gone(DEMO_MEMBERSHIP_ID)

    again = _review(client).json()["token"]
    assert _review_user().id != first
    assert _summary(client, again).json()["account_name"] == "Demo Guardian#0000"


def test_background_sync_skips_the_review_account(client):
    _review(client)
    assert hosted_sync.tick(run=lambda _: None) == []


def test_only_the_review_account_can_be_seeded(client, bungie):  # noqa: F811
    bungie.add("alice-code", bungie_id=11, destiny_id=111, name="Alice#0001")
    _sign_in(client, "alice-code")
    with shared_session_scope() as db:
        alice = db.query(User).filter_by(bungie_membership_id=11).one()
    with user_context(alice.id), pytest.raises(DemoError):
        seed_review_account()
