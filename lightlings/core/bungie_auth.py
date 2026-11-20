from __future__ import annotations

import logging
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
        if account is None:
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


def get_bungie_client(config: AppConfig | None = None) -> BungieClient | None:
    # None if the Bungie app credentials aren't set
    bungie = (config or load_config()).bungie
    if not bungie.configured:
        logger.info("Bungie API not configured (LL_BUNGIE_API_KEY / LL_BUNGIE_CLIENT_ID)")
        return None

    cfg = BungieConfig(
        api_key=bungie.api_key,
        client_id=bungie.client_id,
        client_secret=bungie.client_secret,
    )
    return BungieClient(cfg, token_store=DbTokenStore())


def parse_redirect(redirect_url: str, expected_state: str) -> str:
    query = parse_qs(urlparse(redirect_url.strip()).query)

    if "error" in query:
        raise BungieAuthError(f"Authorization denied: {query['error'][0]}")
    if query.get("state", [None])[0] != expected_state:
        raise BungieAuthError("State mismatch - use the URL from this authorization attempt")
    if "code" not in query:
        raise BungieAuthError("No authorization code in that URL")

    return query["code"][0]


def _pick_membership(memberships: dict[str, Any]) -> dict[str, Any]:
    destiny = memberships.get("destinyMemberships") or []
    if not destiny:
        raise BungieAuthError("This Bungie account has no Destiny 2 memberships")

    # Cross-save accounts report the active platform as the primary membership
    primary_id = memberships.get("primaryMembershipId")
    return next((m for m in destiny if m["membershipId"] == primary_id), destiny[0])


def link_account(client: BungieClient, code: str) -> dict[str, Any]:
    tokens = client.exchange_code(code)
    memberships = client.get_memberships_for_current_user(token=tokens.access_token)
    membership = _pick_membership(memberships)

    display_name = (memberships.get("bungieNetUser") or {}).get("uniqueName")

    switched = save_account(
        bungie_membership_id=tokens.bungie_membership_id,
        membership_type=membership["membershipType"],
        destiny_membership_id=int(membership["membershipId"]),
        display_name=display_name,
        access_token=tokens.access_token,
        access_expires_at=tokens.access_expires_at,
        refresh_token=tokens.refresh_token,
        refresh_expires_at=tokens.refresh_expires_at,
    )

    logger.info(
        "Linked Bungie account %s (membership type %s)",
        display_name, membership["membershipType"],
    )
    return {
        "display_name": display_name,
        "membership_type": membership["membershipType"],
        "destiny_membership_id": int(membership["membershipId"]),
        "refresh_tokens": tokens.refresh_token is not None,
        "switched_accounts": switched,
    }
