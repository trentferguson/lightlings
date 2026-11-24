from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import func
from sqlalchemy.orm.attributes import flag_modified

from .base import session_scope, utcnow
from .models import (
    ActivityRun,
    BountyClaim,
    BungieAccount,
    Character,
    CompanionEquip,
    Completion,
    Expedition,
    ManualCheck,
    RecordState,
    SyncRun,
    WishClaim,
)

logger = logging.getLogger(__name__)

# Single-user app: the linked account always lives at this id
ACCOUNT_ID = 1

# Everything that belongs to a specific Destiny account (the catalog doesn't).
# Equip history, bounty claims, wish grants and expeditions feed Bond, which is
# earned on an account, so they reset too. The active-companion preference doesn't.
ACCOUNT_DATA_TABLES = (
    Completion, ManualCheck, RecordState, ActivityRun, Character, SyncRun,
    CompanionEquip, BountyClaim, WishClaim, Expedition,
)


def get_account() -> BungieAccount | None:
    with session_scope() as db:
        return db.get(BungieAccount, ACCOUNT_ID)


def save_account(
    bungie_membership_id: int,
    membership_type: int,
    destiny_membership_id: int,
    display_name: str | None,
    access_token: str,
    access_expires_at: datetime,
    refresh_token: str | None,
    refresh_expires_at: datetime | None,
) -> bool:
    # Upsert. Re-linking the same account keeps its data; linking a *different* account
    # wipes the old one's synced data and completions so they don't mix. Returns True if
    # a wipe happened.
    with session_scope() as db:
        existing = db.get(BungieAccount, ACCOUNT_ID)
        switched = existing is not None and existing.destiny_membership_id != destiny_membership_id

        if switched:
            logger.warning(
                "Switching Bungie accounts (%s -> %s): clearing previous account's data",
                existing.destiny_membership_id, destiny_membership_id,
            )
            for model in ACCOUNT_DATA_TABLES:
                db.query(model).delete()

        account = BungieAccount(
            id=ACCOUNT_ID,
            bungie_membership_id=bungie_membership_id,
            membership_type=membership_type,
            destiny_membership_id=destiny_membership_id,
            display_name=display_name,
            access_token=access_token,
            access_expires_at=access_expires_at,
            refresh_token=refresh_token,
            refresh_expires_at=refresh_expires_at,
            updated_at=utcnow(),
        )
        if switched:
            account.last_synced_at = None
            account.tracking_started_at = None
            account.history_mode = None
        db.merge(account)

    return switched


def save_signed_in_account(
    bungie_membership_id: int,
    membership_type: int,
    destiny_membership_id: int,
    display_name: str | None,
    access_token: str,
    access_expires_at: datetime,
    refresh_token: str | None,
    refresh_expires_at: datetime | None,
) -> bool:
    # Hosted sign-in. Never deletes anything (docs/hosting-review.md B4): a different
    # Destiny membership is kept as pending for the player to decide on. Returns True
    # if one is pending.
    with session_scope() as db:
        account = db.get(BungieAccount, ACCOUNT_ID)
        if account is None:
            db.add(BungieAccount(
                id=ACCOUNT_ID, bungie_membership_id=bungie_membership_id,
                membership_type=membership_type, destiny_membership_id=destiny_membership_id,
                display_name=display_name, access_token=access_token,
                access_expires_at=access_expires_at, refresh_token=refresh_token,
                refresh_expires_at=refresh_expires_at, updated_at=utcnow(),
            ))
            return False

        if account.destiny_membership_id == destiny_membership_id:
            account.pending_destiny_membership_id = None
            account.pending_membership_type = None
        else:
            logger.warning("Signed in with a different Destiny membership: kept as pending")
            account.pending_destiny_membership_id = destiny_membership_id
            account.pending_membership_type = membership_type
        account.display_name = display_name
        account.access_token = access_token
        account.access_expires_at = access_expires_at
        account.refresh_token = refresh_token
        account.refresh_expires_at = refresh_expires_at
        account.updated_at = utcnow()
        return account.pending_destiny_membership_id is not None


def mark_synced() -> None:
    with session_scope() as db:
        account = db.get(BungieAccount, ACCOUNT_ID)
        if account is None:
            return
        account.last_synced_at = utcnow()
        if account.tracking_started_at is None:
            # The first sync run's start; also backfills accounts synced before this column existed
            first_run = db.query(func.min(SyncRun.started_at)).scalar()
            account.tracking_started_at = first_run or account.last_synced_at


def update_tokens(
    access_token: str,
    access_expires_at: datetime,
    refresh_token: str | None,
    refresh_expires_at: datetime | None,
) -> None:
    with session_scope() as db:
        account = db.get(BungieAccount, ACCOUNT_ID)
        if account is None:
            raise RuntimeError("No Bungie account linked")
        account.access_token = access_token
        account.access_expires_at = access_expires_at
        account.refresh_token = refresh_token
        account.refresh_expires_at = refresh_expires_at
        # Written even when unchanged, so a plaintext token from before LL_TOKEN_KEY
        # gets encrypted on the first refresh
        flag_modified(account, "access_token")
        flag_modified(account, "refresh_token")
        account.updated_at = utcnow()
