from __future__ import annotations

from pydantic import BaseModel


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
