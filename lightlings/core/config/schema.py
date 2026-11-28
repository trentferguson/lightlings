from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import BaseModel

REVIEW_CODE_MIN = 24


def _valid_fernet_keys(token_key: str) -> bool:
    from cryptography.fernet import Fernet

    keys = [k.strip() for k in token_key.split(",") if k.strip()]
    try:
        for key in keys:
            Fernet(key)
    except ValueError:
        return False
    return bool(keys)


class BungieSettings(BaseModel):
    api_key: str | None = None
    client_id: str | None = None
    # Only Confidential Bungie apps get a secret (and refresh tokens)
    client_secret: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.api_key and self.client_id)


class AppConfig(BaseModel):
    bungie: BungieSettings = BungieSettings()
    # Bearer token the app must send. None = auth disabled (local dev only)
    api_token: str | None = None
    # Background sync interval. 0 disables the scheduler.
    sync_interval_minutes: int = 15
    # Testing switch: expeditions come home the moment they're sent
    instant_expeditions: bool = False
    # Your time zone (IANA name, e.g. "America/Chicago"), for companion traits like
    # "runs after 10pm". Destiny's resets stay in UTC regardless.
    timezone: str = "UTC"
    log_level: str = "INFO"
    # selfhost: one user, one file (LL_DB), static LL_API_TOKEN. hosted: many users who
    # sign in with Bungie, a shared.sqlite plus one file per user under data_dir.
    mode: Literal["selfhost", "hosted"] = "selfhost"
    data_dir: Path = Path("data")
    # Fernet key(s) for the Bungie tokens at rest, comma-separated for rotation
    token_key: str | None = None
    # Bungie requests per second, shared by every user (Bungie limits per API key)
    bungie_rate: float = 10.0
    # Hosted sign-in hands the login code back to the app at <app_scheme>://auth
    app_scheme: str = "lightlings"
    # Apps older than this are told to update (web/app_version.py). None = no check.
    min_app_version: str | None = None
    # Where the update screen's button goes: the TestFlight link now, the App Store later
    app_update_url: str | None = None
    # Hosted: signs App Review into a demo account (POST /auth/review). None = off.
    review_code: str | None = None

    @property
    def hosted(self) -> bool:
        return self.mode == "hosted"

    def startup_problems(self) -> list[str]:
        # Hosted mode refuses to start on any of these rather than run half-configured
        if not self.hosted:
            return []
        problems = []
        if not self.bungie.configured:
            problems.append("LL_BUNGIE_API_KEY and LL_BUNGIE_CLIENT_ID are required")
        if not self.bungie.client_secret:
            # Without it Bungie gives no refresh tokens: everyone re-signs in hourly
            problems.append("LL_BUNGIE_CLIENT_SECRET is required (a Confidential Bungie app)")
        if not self.token_key:
            problems.append("LL_TOKEN_KEY is required (encrypts Bungie tokens at rest)")
        elif not _valid_fernet_keys(self.token_key):
            problems.append("LL_TOKEN_KEY must be Fernet keys, comma-separated")
        if self.instant_expeditions:
            problems.append("LL_INSTANT_EXPEDITIONS must be off")
        if self.review_code is not None and len(self.review_code) < REVIEW_CODE_MIN:
            # It's the only thing between the internet and a session, so it can't be guessable
            problems.append(f"LL_REVIEW_CODE must be at least {REVIEW_CODE_MIN} characters")
        return problems
