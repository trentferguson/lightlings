from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.exc import IntegrityError

from .bungie_auth import NoDestinyMembership, fetch_identity, get_bungie_client
from .config import load_config
from .db import user_context, utcnow
from .db.account import get_account, save_signed_in_account
from .db.shared import AuthState, LoginCode, User, shared_session_scope
from .db.users import new_user_id, open_user_database
from .demo import DEMO_MEMBERSHIP_ID, DEMO_NAME, seed_review_account
from .integrations.bungie_client import BungieAPIError
from .ready import ensure_ready, forget_ready, lock_for
from .sessions import create_session, hash_token

logger = logging.getLogger(__name__)

# Hosted sign-in (docs/hosting-review.md S1). Bungie's OAuth has no PKCE, so the proof
# runs between the app and this server instead:
#   1. the app makes a secret verifier and sends only challenge = SHA-256(verifier)
#   2. /auth/start remembers the challenge under a random OAuth state, sends the
#      browser to Bungie
#   3. /auth/callback (Bungie's redirect) signs the player in and deep-links a
#      one-minute login code back to the app
#   4. /auth/exchange trades code + verifier for a session token
# A code intercepted from the deep link is useless without the verifier, and the
# verifier ties the login to the app that started it (no login CSRF). Session tokens
# never appear in a URL.

STATE_LIFETIME = timedelta(minutes=10)
CODE_LIFETIME = timedelta(seconds=60)

# base64url SHA-256, no padding
_CHALLENGE = re.compile(r"[A-Za-z0-9_-]{43}")
# PKCE's verifier rules (RFC 7636): 43-128 unreserved characters
_VERIFIER = re.compile(r"[A-Za-z0-9._~-]{43,128}")


class SignInError(Exception):
    # `code` is what the app is told (deep link ?error= or the API's detail)
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def challenge_for(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode()).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def start_signin(challenge: str, now: datetime | None = None) -> str:
    # -> the Bungie authorize URL to send the browser to
    if not _CHALLENGE.fullmatch(challenge or ""):
        raise SignInError("bad_request", "challenge must be base64url SHA-256 (43 chars)")
    client = get_bungie_client()
    if client is None:
        raise SignInError("unavailable", "Bungie API not configured")
    now = now or utcnow()
    state = secrets.token_urlsafe(32)
    with shared_session_scope() as db:
        _prune(db, now)
        db.add(AuthState(state=state, challenge=challenge, expires_at=now + STATE_LIFETIME))
    return client.authorize_url(state)


@dataclass
class SignedIn:
    login_code: str
    user_id: str
    new_user: bool
    membership_pending: bool


def finish_signin(code: str | None, state: str | None, error: str | None = None,
                  now: datetime | None = None) -> SignedIn:
    # Bungie's redirect. The state is single use: loaded and deleted in one go.
    now = now or utcnow()
    with shared_session_scope() as db:
        pending = db.get(AuthState, state) if state else None
        if pending is not None:
            db.delete(pending)
    if pending is None or pending.expires_at <= now:
        raise SignInError("expired", "Unknown or expired sign-in; start again")
    if error:
        raise SignInError("denied", f"Bungie sign-in was cancelled: {error}")
    if not code:
        raise SignInError("bungie", "Bungie sent no authorization code")

    client = get_bungie_client()
    if client is None:
        raise SignInError("unavailable", "Bungie API not configured")
    try:
        identity = fetch_identity(client, code)
    except NoDestinyMembership as exc:
        raise SignInError("no_destiny", str(exc)) from exc
    except BungieAPIError as exc:
        raise SignInError("bungie", str(exc)) from exc

    try:
        user_id, new_user = _find_or_create_user(identity.tokens.bungie_membership_id,
                                                 identity.display_name, now)
    except IntegrityError:
        # Two first sign-ins at once (two phones): the other one made the user
        user_id, new_user = _find_or_create_user(identity.tokens.bungie_membership_id,
                                                 identity.display_name, now)
    open_user_database(user_id)
    ensure_ready(user_id)
    with user_context(user_id):
        membership_pending = save_signed_in_account(**identity.account_fields())

    login_code = secrets.token_urlsafe(32)
    with shared_session_scope() as db:
        db.add(LoginCode(code_hash=hash_token(login_code), user_id=user_id,
                         challenge=pending.challenge, expires_at=now + CODE_LIFETIME))
    logger.info("Signed in user %s (%s)", user_id[:8], "new" if new_user else "returning")
    return SignedIn(login_code, user_id, new_user, membership_pending)


def exchange_code(login_code: str, verifier: str, now: datetime | None = None) -> str:
    # -> a session token. The code is single use, even when the verifier is wrong.
    now = now or utcnow()
    if not _VERIFIER.fullmatch(verifier or ""):
        raise SignInError("bad_request", "verifier must be 43-128 URL-safe characters")
    with shared_session_scope() as db:
        row = db.get(LoginCode, hash_token(login_code or ""))
        if row is not None:
            db.delete(row)
    if row is None or row.expires_at <= now:
        raise SignInError("expired", "Unknown or expired login code; sign in again")
    if not hmac.compare_digest(challenge_for(verifier), row.challenge):
        raise SignInError("mismatch", "This sign-in was started by a different app")
    with shared_session_scope() as db:
        user = db.get(User, row.user_id)
        if user is None or user.deleted_at is not None:
            raise SignInError("expired", "That account no longer exists")
    return create_session(row.user_id, now=now)


def review_signin(code: str, now: datetime | None = None) -> str:
    # App Review can't sign in with Bungie (new-device checks on Steam/Xbox, and no
    # Destiny history to look at), so LL_REVIEW_CODE signs into one shared demo account
    # instead: seeded data, sync disabled, no Bungie tokens. -> a session token.
    expected = load_config().review_code
    if not expected:
        raise SignInError("unavailable", "Review sign-in is off")
    if not hmac.compare_digest((code or "").strip().encode(), expected.encode()):
        logger.warning("Review sign-in with a wrong code")
        raise SignInError("wrong_code", "That review code isn't right")

    now = now or utcnow()
    try:
        user_id, _ = _find_or_create_user(DEMO_MEMBERSHIP_ID, DEMO_NAME, now)
    except IntegrityError:
        user_id, _ = _find_or_create_user(DEMO_MEMBERSHIP_ID, DEMO_NAME, now)
    open_user_database(user_id)
    ensure_ready(user_id)
    # Seeded on first use, and again after Delete account (a new user, an empty file)
    with lock_for(user_id), user_context(user_id):
        if get_account() is None:
            seed_review_account()
            seeded = True
        else:
            seeded = False
    if seeded:
        # The seed wiped and rebuilt the file under ensure_ready's cache
        forget_ready(user_id)
        ensure_ready(user_id)
    logger.info("Review sign-in (%s)", "seeded" if seeded else "existing")
    return create_session(user_id, now=now)


def _find_or_create_user(bungie_membership_id: int, display_name: str | None,
                         now: datetime) -> tuple[str, bool]:
    # Keyed by the Bungie.net account, never the Destiny membership (B4)
    with shared_session_scope() as db:
        user = db.query(User).filter_by(bungie_membership_id=bungie_membership_id).one_or_none()
        if user is not None:
            if user.deleted_at is not None:
                raise SignInError("expired", "This account is being deleted; try again later")
            user.display_name = display_name
            user.last_seen_at = now
            # Fresh tokens: background sync picks them up again, starting now
            user.reauth_required_at = None
            user.next_sync_at = None
            return user.id, False
        user = User(id=new_user_id(), bungie_membership_id=bungie_membership_id,
                    display_name=display_name, created_at=now, last_seen_at=now)
        db.add(user)
        return user.id, True


def _prune(db, now: datetime) -> None:
    # Abandoned sign-ins; cheap enough to do on every start
    db.execute(delete(AuthState).where(AuthState.expires_at <= now))
    db.execute(delete(LoginCode).where(LoginCode.expires_at <= now))
