from datetime import timedelta

import pytest

from lightlings.core.bungie_auth import DbTokenStore, link_account, parse_redirect
from lightlings.core.db.account import get_account
from lightlings.core.db.base import utcnow
from lightlings.core.integrations.bungie_client import (
    BungieAPIError,
    BungieAuthError,
    BungieClient,
    BungieConfig,
    TokenSet,
)


class FakeResponse:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = body
        self.text = str(body)

    def json(self):
        if self._body is None:
            raise ValueError("no JSON")
        return self._body


class FakeSession:
    # Serves queued responses in order and records every call
    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def _next(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        return self.responses.pop(0)

    def get(self, url, **kwargs):
        return self._next("GET", url, **kwargs)

    def post(self, url, **kwargs):
        return self._next("POST", url, **kwargs)


class MemoryTokenStore:
    def __init__(self, tokens=None):
        self.tokens = tokens
        self.saved = []

    def load(self):
        return self.tokens

    def save(self, tokens):
        self.tokens = tokens
        self.saved.append(tokens)


def ok(response):
    return FakeResponse(200, {"ErrorCode": 1, "ErrorStatus": "Success", "Response": response})


def token_body(refresh=False):
    body = {"access_token": "access-1", "expires_in": 3600, "membership_id": "42"}
    if refresh:
        body |= {"refresh_token": "refresh-1", "refresh_expires_in": 7776000}
    return FakeResponse(200, body)


def make_client(*responses, secret=None, store=None):
    client = BungieClient(
        BungieConfig(api_key="key", client_id="123", client_secret=secret),
        token_store=store,
        sleep=lambda _s: None,
    )
    client.session = FakeSession(*responses)
    return client


def tokens(access_in=3600, refresh_in=None):
    now = utcnow()
    return TokenSet(
        access_token="stored-access",
        access_expires_at=now + timedelta(seconds=access_in),
        refresh_token="stored-refresh" if refresh_in else None,
        refresh_expires_at=now + timedelta(seconds=refresh_in) if refresh_in else None,
        bungie_membership_id=42,
    )


def sent(client, call=0):
    return client.session.calls[call][2]


def test_oauth_code_exchange():
    url = make_client().authorize_url("abc")
    assert all(part in url for part in ("client_id=123", "state=abc", "response_type=code"))

    # Public clients send client_id in the body and get no refresh token...
    public = make_client(token_body())
    result = public.exchange_code("the-code")
    assert sent(public)["auth"] is None and sent(public)["data"]["client_id"] == "123"
    assert result.refresh_token is None and result.bungie_membership_id == 42
    # ...confidential ones use Basic auth and do
    confidential = make_client(token_body(refresh=True), secret="shh")
    result = confidential.exchange_code("the-code")
    assert sent(confidential)["auth"] == ("123", "shh")
    assert "client_id" not in sent(confidential)["data"]
    assert result.refresh_token == "refresh-1" and result.refresh_valid

    bad = make_client(FakeResponse(400, {"error": "invalid_grant", "error_description": "bad"}))
    with pytest.raises(BungieAuthError, match="bad"):
        bad.exchange_code("expired-code")

    assert parse_redirect("https://localhost/callback?code=xyz&state=s1", "s1") == "xyz"
    with pytest.raises(BungieAuthError, match="State mismatch"):
        parse_redirect("https://localhost/callback?code=xyz&state=other", "s1")
    with pytest.raises(BungieAuthError, match="denied"):
        parse_redirect("https://localhost/callback?error=access_denied&state=s1", "s1")


def test_access_tokens_are_reused_refreshed_or_need_reauth():
    reused = make_client(store=MemoryTokenStore(tokens()))
    assert reused.access_token() == "stored-access" and reused.session.calls == []

    store = MemoryTokenStore(tokens(access_in=-10, refresh_in=86400))
    assert make_client(token_body(refresh=True), secret="shh", store=store).access_token() == (
        "access-1")
    assert store.saved[0].access_token == "access-1"

    with pytest.raises(BungieAuthError, match="expired"):
        make_client(store=MemoryTokenStore(tokens(access_in=-10))).access_token()
    with pytest.raises(BungieAuthError, match="No Bungie account linked"):
        make_client(store=MemoryTokenStore()).access_token()


def test_requests_unwrap_the_envelope_and_retry_outages():
    assert make_client(ok({"version": "1.0"})).get_manifest() == {"version": "1.0"}
    authed = make_client(ok({}), store=MemoryTokenStore(tokens()))
    authed.get_memberships_for_current_user()
    assert sent(authed)["headers"]["Authorization"] == "Bearer stored-access"
    assert make_client(ok({}), store=MemoryTokenStore(tokens())).get_activity_history(
        3, 1, 2, page=9) == []

    down = make_client(FakeResponse(200, {"ErrorCode": 5, "ErrorStatus": "SystemDisabled",
                                          "Message": "Down"}))
    with pytest.raises(BungieAPIError, match="SystemDisabled") as exc:
        down.get_manifest()
    assert not isinstance(exc.value, BungieAuthError)
    expired = make_client(
        FakeResponse(401, {"ErrorCode": 2111, "ErrorStatus": "AccessTokenHasExpired"}),
        store=MemoryTokenStore(tokens()),
    )
    with pytest.raises(BungieAuthError):
        expired.get_memberships_for_current_user()

    sleeps = []
    throttled = make_client(
        FakeResponse(200, {"ErrorCode": 51, "ErrorStatus": "ThrottleLimitExceeded",
                           "ThrottleSeconds": 5}),
        ok({"version": "1.0"}),
    )
    throttled._sleep = sleeps.append
    assert throttled.get_manifest() == {"version": "1.0"} and sleeps == [5]
    outage = make_client(FakeResponse(503), FakeResponse(503), FakeResponse(503))
    with pytest.raises(BungieAPIError):
        outage.get_manifest()
    assert len(outage.session.calls) == 3  # gives up after a few tries


def test_linking_saves_the_primary_membership():
    memberships = {
        "bungieNetUser": {"uniqueName": "Guardian#1234"},
        "primaryMembershipId": "222",
        "destinyMemberships": [
            {"membershipId": "111", "membershipType": 1},
            {"membershipId": "222", "membershipType": 3},
        ],
    }
    client = make_client(token_body(refresh=True), ok(memberships), secret="shh")
    assert link_account(client, "the-code")["membership_type"] == 3
    account = get_account()
    assert (account.destiny_membership_id, account.display_name) == (222, "Guardian#1234")
    assert DbTokenStore().load().refresh_token == "refresh-1"
