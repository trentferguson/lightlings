from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import parse_qs, urlparse

from .config import AppConfig, load_config
from .db.account import get_account, save_account, update_tokens
from .integrations.bungie_client import (
    BungieAuthError,
    BungieClient,
    BungieConfig,
    TokenSet,
)

logger = logging.getLogger(__name__)


class DbTokenStore:
    def load(self) -> TokenSet | None:
        account = get_account()
        if account is None or account.access_token is None:
            # Unlinked, or tokens the current key can't decrypt: sign in again
            return None
        return TokenSet(
            access_token=account.access_token,
            access_expires_at=account.access_expires_at,
            refresh_token=account.refresh_token,
            refresh_expires_at=account.refresh_expires_at,
            bungie_membership_id=account.bungie_membership_id,
        )

    def save(self, tokens: TokenSet) -> None:
        update_tokens(
            access_token=tokens.access_token,
            access_expires_at=tokens.access_expires_at,
            refresh_token=tokens.refresh_token,
            refresh_expires_at=tokens.refresh_expires_at,
        )


def get_bungie_client(
    config: AppConfig | None = None, background: bool = False
) -> BungieClient | None:
    # None if the Bungie app credentials aren't set. background: a scheduled sync, which
    # yields to the ones players are waiting on.
    bungie = (config or load_config()).bungie
    if not bungie.configured:
        logger.info("Bungie API not configured (LL_BUNGIE_API_KEY / LL_BUNGIE_CLIENT_ID)")
        return None

    cfg = BungieConfig(
        api_key=bungie.api_key,
        client_id=bungie.client_id,
        client_secret=bungie.client_secret,
    )
    return BungieClient(cfg, token_store=DbTokenStore(), background=background)


def parse_redirect(redirect_url: str, expected_state: str) -> str:
    query = parse_qs(urlparse(redirect_url.strip()).query)

    if "error" in query:
        raise BungieAuthError(f"Authorization denied: {query['error'][0]}")
    if query.get("state", [None])[0] != expected_state:
        raise BungieAuthError("State mismatch - use the URL from this authorization attempt")
    if "code" not in query:
        raise BungieAuthError("No authorization code in that URL")

    return query["code"][0]


class NoDestinyMembership(BungieAuthError):
    pass


def _pick_membership(memberships: dict[str, Any]) -> dict[str, Any]:
    destiny = memberships.get("destinyMemberships") or []
    if not destiny:
        raise NoDestinyMembership("This Bungie account has no Destiny 2 memberships")

    # Cross-save accounts report the active platform as the primary membership
    primary_id = memberships.get("primaryMembershipId")
    return next((m for m in destiny if m["membershipId"] == primary_id), destiny[0])


@dataclass
class BungieIdentity:
    # Who just signed in with Bungie, and their tokens. Saving it is up to the caller:
    # the self-host CLI may wipe on an account switch, hosted sign-in never does.
    tokens: TokenSet
    membership_type: int
    destiny_membership_id: int
    display_name: str | None

    def account_fields(self) -> dict[str, Any]:
        return {
            "bungie_membership_id": self.tokens.bungie_membership_id,
            "membership_type": self.membership_type,
            "destiny_membership_id": self.destiny_membership_id,
            "display_name": self.display_name,
            "access_token": self.tokens.access_token,
            "access_expires_at": self.tokens.access_expires_at,
            "refresh_token": self.tokens.refresh_token,
            "refresh_expires_at": self.tokens.refresh_expires_at,
        }


def fetch_identity(client: BungieClient, code: str) -> BungieIdentity:
    tokens = client.exchange_code(code)
    memberships = client.get_memberships_for_current_user(token=tokens.access_token)
    membership = _pick_membership(memberships)
    return BungieIdentity(
        tokens=tokens,
        membership_type=membership["membershipType"],
        destiny_membership_id=int(membership["membershipId"]),
        display_name=(memberships.get("bungieNetUser") or {}).get("uniqueName"),
    )


def link_account(client: BungieClient, code: str) -> dict[str, Any]:
    # Self-host: the CLI's `auth`
    identity = fetch_identity(client, code)
    switched = save_account(**identity.account_fields())

    logger.info(
        "Linked Bungie account %s (membership type %s)",
        identity.display_name, identity.membership_type,
    )
    return {
        "display_name": identity.display_name,
        "membership_type": identity.membership_type,
        "destiny_membership_id": identity.destiny_membership_id,
        "refresh_tokens": identity.tokens.refresh_token is not None,
        "switched_accounts": switched,
    }
