from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlencode

import requests

from ..db.base import utcnow
from .rate_limit import TokenBucket

logger = logging.getLogger(__name__)

BASE_URL = "https://www.bungie.net"
API_ROOT = f"{BASE_URL}/Platform"
STATS_ROOT = "https://stats.bungie.net/Platform"

# DestinyComponentType values for GetProfile
COMPONENT_PROFILES = 100
COMPONENT_CHARACTERS = 200
COMPONENT_RECORDS = 900

# Biggest page of activity history Bungie allows
HISTORY_PAGE_SIZE = 250

AUTH_ERROR_STATUSES = {
    "WebAuthRequired",
    "AccessTokenHasExpired",
    "AuthorizationRecordExpired",
    "AuthorizationRecordRevoked",
}

# Refresh a little early so a token never expires mid-sync
TOKEN_EXPIRY_MARGIN = timedelta(seconds=60)

MAX_RETRIES = 3

# Requests per second across every user (LL_BUNGIE_RATE). Bungie's limit is per API key.
DEFAULT_RATE = 10.0

_bucket: TokenBucket | None = None
# One connection pool per API key, shared by every user's client. Safe: the key is the
# only session-wide header, and each request carries its own bearer token.
_sessions: dict[str, requests.Session] = {}
_shared_guard = threading.Lock()


def configure_rate_limit(rate: float) -> None:
    global _bucket
    with _shared_guard:
        _bucket = TokenBucket(rate)


def _rate_limit() -> TokenBucket:
    global _bucket
    with _shared_guard:
        if _bucket is None:
            _bucket = TokenBucket(DEFAULT_RATE)
        return _bucket


def _shared_session(api_key: str) -> requests.Session:
    with _shared_guard:
        session = _sessions.get(api_key)
        if session is None:
            session = requests.Session()
            session.headers["X-API-Key"] = api_key
            _sessions[api_key] = session
        return session

# Bungie-side outages worth retrying, including Cloudflare's 52x origin errors
RETRYABLE_STATUS_CODES = {502, 503, 504, 520, 521, 522, 523, 524}


class BungieAPIError(RuntimeError):
    def __init__(self, message: str, error_status: str | None = None) -> None:
        super().__init__(message)
        self.error_status = error_status


class BungieAuthError(BungieAPIError):
    # Not linked, or tokens expired with no way to refresh - run `auth` again
    pass


@dataclass
class TokenSet:
    access_token: str
    access_expires_at: datetime
    refresh_token: str | None
    refresh_expires_at: datetime | None
    bungie_membership_id: int

    @classmethod
    def from_response(cls, data: dict[str, Any]) -> TokenSet:
        now = utcnow()
        refresh_in = data.get("refresh_expires_in")
        return cls(
            access_token=data["access_token"],
            access_expires_at=now + timedelta(seconds=data["expires_in"]),
            # Public Bungie apps get no refresh token
            refresh_token=data.get("refresh_token"),
            refresh_expires_at=now + timedelta(seconds=refresh_in) if refresh_in else None,
            bungie_membership_id=int(data["membership_id"]),
        )

    @property
    def access_valid(self) -> bool:
        return utcnow() + TOKEN_EXPIRY_MARGIN < self.access_expires_at

    @property
    def refresh_valid(self) -> bool:
        return bool(
            self.refresh_token
            and self.refresh_expires_at
            and utcnow() + TOKEN_EXPIRY_MARGIN < self.refresh_expires_at
        )


class TokenStore(Protocol):
    # Keeps the client from knowing where tokens live (the DB in the app, memory in tests)
    def load(self) -> TokenSet | None: ...
    def save(self, tokens: TokenSet) -> None: ...


@dataclass
class BungieConfig:
    api_key: str
    client_id: str
    client_secret: str | None = None


class BungieClient:
    def __init__(
        self,
        cfg: BungieConfig,
        token_store: TokenStore | None = None,
        sleep: Callable[[float], None] = time.sleep,
        background: bool = False,
    ) -> None:
        self.cfg = cfg
        self.token_store = token_store
        self._sleep = sleep
        # Scheduled syncs yield to ones a player is waiting on
        self.background = background
        self.session = _shared_session(cfg.api_key)

    def authorize_url(self, state: str) -> str:
        params = {"client_id": self.cfg.client_id, "response_type": "code", "state": state}
        return f"{BASE_URL}/en/OAuth/Authorize?{urlencode(params)}"

    def exchange_code(self, code: str) -> TokenSet:
        return self._token_request({"grant_type": "authorization_code", "code": code})

    def refresh(self, refresh_token: str) -> TokenSet:
        return self._token_request({"grant_type": "refresh_token", "refresh_token": refresh_token})

    def _token_request(self, data: dict[str, str]) -> TokenSet:
        # Confidential clients use Basic auth; public ones just send client_id
        auth = None
        if self.cfg.client_secret:
            auth = (self.cfg.client_id, self.cfg.client_secret)
        else:
            data = {**data, "client_id": self.cfg.client_id}

        _rate_limit().take(self.background)
        resp = self.session.post(f"{API_ROOT}/App/OAuth/Token/", data=data, auth=auth, timeout=30)
        if resp.status_code != 200:
            # OAuth errors are {"error", "error_description"}, not Bungie's usual envelope
            try:
                body = resp.json()
                detail = body.get("error_description") or body.get("error")
            except ValueError:
                detail = resp.text[:200]
            raise BungieAuthError(f"Token request failed ({resp.status_code}): {detail}")

        return TokenSet.from_response(resp.json())

    def access_token(self) -> str:
        tokens = self.token_store.load() if self.token_store else None
        if tokens is None:
            raise BungieAuthError(
                "No Bungie account linked. Run: python -m lightlings auth"
            )

        if tokens.access_valid:
            return tokens.access_token

        if not tokens.refresh_valid:
            raise BungieAuthError(
                "Bungie tokens expired and can't be refreshed. "
                "Run: python -m lightlings auth"
            )

        logger.info("Refreshing Bungie access token")
        refreshed = self.refresh(tokens.refresh_token)
        self.token_store.save(refreshed)
        return refreshed.access_token

    def _get(
        self,
        url: str,
        params: dict[str, Any] | None = None,
        auth: bool = False,
        token: str | None = None,
    ) -> Any:
        headers = {}
        if auth or token:
            headers["Authorization"] = f"Bearer {token or self.access_token()}"

        for attempt in range(1, MAX_RETRIES + 1):
            _rate_limit().take(self.background)
            try:
                resp = self.session.get(url, params=params, headers=headers, timeout=30)
            except (requests.ConnectionError, requests.Timeout) as exc:
                if attempt == MAX_RETRIES:
                    raise BungieAPIError(f"Could not reach Bungie: {exc}") from exc
                self._backoff(attempt)
                continue

            try:
                body = resp.json()
            except ValueError:
                body = {}

            error_status = body.get("ErrorStatus")

            throttled = resp.status_code == 429 or "Throttle" in (error_status or "")
            if (throttled or resp.status_code in RETRYABLE_STATUS_CODES) and attempt < MAX_RETRIES:
                self._backoff(attempt, body.get("ThrottleSeconds", 0))
                continue

            if body.get("ErrorCode") == 1:
                return body.get("Response")

            if error_status in AUTH_ERROR_STATUSES:
                raise BungieAuthError(f"Bungie auth error: {body.get('Message')}", error_status)
            if error_status:
                raise BungieAPIError(
                    f"Bungie error {error_status}: {body.get('Message')}", error_status
                )
            raise BungieAPIError(f"Bungie returned HTTP {resp.status_code}")

        raise AssertionError("unreachable")

    def _backoff(self, attempt: int, throttle_seconds: float = 0) -> None:
        delay = max(throttle_seconds, 2 ** (attempt - 1))
        logger.warning("Bungie request retry %d in %.1fs", attempt, delay)
        self._sleep(delay)

    def ping(self) -> tuple[bool, str | None]:
        # Health check through the public Manifest endpoint (API key only, no OAuth)
        try:
            self.get_manifest()
            return True, None
        except BungieAPIError as exc:
            return False, str(exc)

    def get_manifest(self) -> dict[str, Any]:
        return self._get(f"{API_ROOT}/Destiny2/Manifest/")

    def get_memberships_for_current_user(self, token: str | None = None) -> dict[str, Any]:
        return self._get(f"{API_ROOT}/User/GetMembershipsForCurrentUser/", auth=True, token=token)

    def get_profile(
        self, membership_type: int, membership_id: int, components: list[int]
    ) -> dict[str, Any]:
        return self._get(
            f"{API_ROOT}/Destiny2/{membership_type}/Profile/{membership_id}/",
            params={"components": ",".join(str(c) for c in components)},
            auth=True,
        )

    def get_account_stats(self, membership_type: int, membership_id: int) -> dict[str, Any]:
        # Unlike GetProfile, this includes deleted characters
        return self._get(
            f"{API_ROOT}/Destiny2/{membership_type}/Account/{membership_id}/Stats/",
            auth=True,
        )

    def get_activity_history(
        self,
        membership_type: int,
        membership_id: int,
        character_id: int,
        page: int = 0,
        count: int = HISTORY_PAGE_SIZE,
        mode: int = 0,
    ) -> list[dict[str, Any]]:
        # Newest first. Returns [] once paged past the end of history.
        resp = self._get(
            f"{API_ROOT}/Destiny2/{membership_type}/Account/{membership_id}"
            f"/Character/{character_id}/Stats/Activities/",
            params={"page": page, "count": count, "mode": mode},
            auth=True,
        )
        return (resp or {}).get("activities", [])

    def get_pgcr(self, instance_id: int) -> dict[str, Any]:
        return self._get(f"{STATS_ROOT}/Destiny2/Stats/PostGameCarnageReport/{instance_id}/")
