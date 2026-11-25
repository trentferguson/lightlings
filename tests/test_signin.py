import logging
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from lightlings.core import signin
from lightlings.core.db import BungieAccount, ManualCheck, session_scope, user_context, utcnow
from lightlings.core.db.shared import LoginCode, User, shared_session_scope
from lightlings.core.db.users import user_database_path
from lightlings.core.integrations.bungie_client import BungieAuthError, TokenSet
from lightlings.core.logging_config import _HideAuthUrls, _HideClientAddress
from lightlings.core.matcher import set_manual_check
from lightlings.web.app import create_app


class FakeBungie:
    # Stands in for Bungie's OAuth: each code maps to the player who'd sign in with it
    def __init__(self):
        self.players = {}

    def add(self, code, bungie_id, destiny_id, name, destiny=True):
        self.players[code] = (bungie_id, destiny_id, name, destiny)

    def authorize_url(self, state):
        return f"https://www.bungie.net/en/OAuth/Authorize?state={state}"

    def exchange_code(self, code):
        if code not in self.players:
            raise BungieAuthError("Token request failed (400): invalid code")
        return TokenSet(access_token=f"access-{code}",
                        access_expires_at=utcnow() + timedelta(hours=1),
                        refresh_token=f"refresh-{code}",
                        refresh_expires_at=utcnow() + timedelta(days=90),
                        bungie_membership_id=self.players[code][0])

    def get_memberships_for_current_user(self, token):
        bungie_id, destiny_id, name, destiny = self.players[token.removeprefix("access-")]
        memberships = [{"membershipId": str(destiny_id), "membershipType": 3}] if destiny else []
        return {"bungieNetUser": {"uniqueName": name}, "destinyMemberships": memberships,
                "primaryMembershipId": str(destiny_id)}


@pytest.fixture
def bungie(hosted, monkeypatch):
    fake = FakeBungie()
    monkeypatch.setattr(signin, "get_bungie_client", lambda: fake)
    return fake


@pytest.fixture
def client(bungie):
    with TestClient(create_app(), follow_redirects=False) as client:
        yield client


def _new_verifier():
    verifier = secrets.token_urlsafe(32)
    return verifier, signin.challenge_for(verifier)


def _start(client, challenge) -> str:
    response = client.get("/auth/start", params={"challenge": challenge})
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    assert location.netloc == "www.bungie.net"
    return parse_qs(location.query)["state"][0]


def _callback(client, **params) -> dict[str, str]:
    response = client.get("/auth/callback", params=params)
    assert response.status_code == 302
    location = urlparse(response.headers["location"])
    assert (location.scheme, location.netloc) == ("lightlings", "auth")
    return {k: v[0] for k, v in parse_qs(location.query).items()}


def _sign_in(client, bungie_code) -> str:
    verifier, challenge = _new_verifier()
    state = _start(client, challenge)
    login_code = _callback(client, code=bungie_code, state=state)["code"]
    response = client.post("/auth/exchange", json={"code": login_code, "verifier": verifier})
    assert response.status_code == 200, response.json()
    return response.json()["token"]


def _summary(client, token):
    return client.get("/api/summary", headers={"Authorization": f"Bearer {token}"})


def _users():
    with shared_session_scope() as db:
        return db.query(User).all()


def test_signing_in_creates_a_user_once(client, bungie):
    bungie.add("alice-code", bungie_id=11, destiny_id=111, name="Alice#0001")
    token = _sign_in(client, "alice-code")
    assert _summary(client, token).json()["account_name"] == "Alice#0001"
    (alice,) = _users()
    assert alice.bungie_membership_id == 11
    assert user_database_path(alice.id).exists()

    # Signing in again (another phone) finds the same user; both sessions work
    second = _sign_in(client, "alice-code")
    assert second != token
    assert [u.id for u in _users()] == [alice.id]
    assert _summary(client, token).status_code == 200
    assert _summary(client, second).status_code == 200

    bungie.add("bob-code", bungie_id=22, destiny_id=222, name="Bob#0002")
    bob = _sign_in(client, "bob-code")
    assert _summary(client, bob).json()["account_name"] == "Bob#0002"
    assert len(_users()) == 2


def test_every_failure_goes_back_to_the_app(client, bungie):
    bungie.add("alice-code", bungie_id=11, destiny_id=111, name="Alice#0001")
    bungie.add("nodestiny-code", bungie_id=33, destiny_id=0, name="New#0003", destiny=False)
    _, challenge = _new_verifier()

    state = _start(client, challenge)
    assert "code" in _callback(client, code="alice-code", state=state)
    # States are single use: a replayed redirect is refused
    assert _callback(client, code="alice-code", state=state) == {"error": "expired"}
    assert _callback(client, code="alice-code", state="made-up") == {"error": "expired"}
    assert _callback(client, code="alice-code") == {"error": "expired"}

    state = _start(client, challenge)
    assert _callback(client, error="access_denied", state=state) == {"error": "denied"}
    state = _start(client, challenge)
    assert _callback(client, code="wrong-code", state=state) == {"error": "bungie"}
    state = _start(client, challenge)
    assert _callback(client, code="nodestiny-code", state=state) == {"error": "no_destiny"}
    assert [u.bungie_membership_id for u in _users()] == [11]

    # A state older than ten minutes is dead
    state = _start(client, challenge)
    later = utcnow() + signin.STATE_LIFETIME + timedelta(seconds=1)
    with pytest.raises(signin.SignInError, match="expired"):
        signin.finish_signin("alice-code", state, now=later)

    assert client.get("/auth/start", params={"challenge": "short"}).status_code == 400


def test_the_login_code_needs_the_apps_verifier(client, bungie):
    bungie.add("alice-code", bungie_id=11, destiny_id=111, name="Alice#0001")
    verifier, challenge = _new_verifier()

    def login_code():
        return _callback(client, code="alice-code", state=_start(client, challenge))["code"]

    def exchange(code, verifier):
        return client.post("/auth/exchange", json={"code": code, "verifier": verifier})

    # Someone who intercepted the deep link has the code but not the verifier...
    code = login_code()
    other_verifier, _ = _new_verifier()
    response = exchange(code, other_verifier)
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "mismatch"
    # ...and their attempt burns it, so the real app has to sign in again
    assert exchange(code, verifier).json()["detail"]["code"] == "expired"

    code = login_code()
    with shared_session_scope() as db:
        db.get(LoginCode, signin.hash_token(code)).expires_at = utcnow()
    assert exchange(code, verifier).json()["detail"]["code"] == "expired"

    assert exchange(login_code(), "too-short").json()["detail"]["code"] == "bad_request"
    assert exchange("made-up", verifier).json()["detail"]["code"] == "expired"
    assert exchange(login_code(), verifier).status_code == 200


def test_a_changed_destiny_membership_never_wipes(client, bungie):
    bungie.add("before", bungie_id=11, destiny_id=111, name="Alice#0001")
    token = _sign_in(client, "before")
    (alice,) = _users()
    with user_context(alice.id):
        set_manual_check("pit-of-heresy:clear", True)

    # Same Bungie.net account, new cross-save primary
    bungie.add("after", bungie_id=11, destiny_id=999, name="Alice#0001")
    _sign_in(client, "after")
    with user_context(alice.id), session_scope() as db:
        account = db.get(BungieAccount, 1)
        assert account.destiny_membership_id == 111
        assert account.pending_destiny_membership_id == 999
        assert account.access_token == "access-after"
        assert db.query(ManualCheck).count() == 1
    assert _summary(client, token).status_code == 200

    # Back on the original membership: nothing pending any more
    _sign_in(client, "before")
    with user_context(alice.id), session_scope() as db:
        assert db.get(BungieAccount, 1).pending_destiny_membership_id is None


def test_signing_out(client, bungie):
    bungie.add("alice-code", bungie_id=11, destiny_id=111, name="Alice#0001")
    phone, tablet, laptop = (_sign_in(client, "alice-code") for _ in range(3))

    def bearer(token):
        return {"Authorization": f"Bearer {token}"}

    assert client.post("/auth/signout", headers=bearer(phone)).status_code == 204
    assert _summary(client, phone).status_code == 401
    assert _summary(client, tablet).status_code == 200
    assert client.post("/auth/signout", headers=bearer(phone)).status_code == 204

    assert client.post("/auth/signout-all", headers=bearer(phone)).status_code == 401
    assert client.post("/auth/signout-all", headers=bearer(tablet)).status_code == 204
    assert _summary(client, tablet).status_code == 401
    assert _summary(client, laptop).status_code == 401


def test_self_host_has_no_sign_in_routes():
    with TestClient(create_app()) as client:
        assert client.get("/auth/start", params={"challenge": "x" * 43}).status_code == 404


def test_auth_urls_stay_out_of_the_access_log():
    def access_line(path):
        return logging.LogRecord("uvicorn.access", logging.INFO, "", 0,
                                 '%s - "%s %s HTTP/%s" %d',
                                 ("1.2.3.4:5", "GET", path, "1.1", 302), None)

    hide = _HideAuthUrls()
    assert not hide.filter(access_line("/auth/callback?code=secret&state=s"))
    assert hide.filter(access_line("/api/summary"))

    # Hosted logs no IP addresses
    line = access_line("/api/summary")
    assert _HideClientAddress().filter(line)
    assert line.getMessage() == '- - "GET /api/summary HTTP/1.1" 302'
