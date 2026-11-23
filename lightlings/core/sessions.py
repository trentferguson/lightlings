from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta

from sqlalchemy import delete

from .db import utcnow
from .db.shared import AppSession, User, shared_session_scope

# Hosted mode's app sessions (docs/hosting-review.md S1). The app holds a random
# token; only its hash is stored. Sessions slide: 90 days from last use.

SESSION_LIFETIME = timedelta(days=90)
# Reads shouldn't all become writes: last_used_at (and the expiry) move at most hourly
TOUCH_EVERY = timedelta(hours=1)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_session(user_id: str, now: datetime | None = None) -> str:
    now = now or utcnow()
    token = secrets.token_urlsafe(32)
    with shared_session_scope() as db:
        db.add(AppSession(
            token_hash=hash_token(token), user_id=user_id, created_at=now,
            last_used_at=now, expires_at=now + SESSION_LIFETIME,
        ))
    return token


def resolve_session(token: str, now: datetime | None = None) -> str | None:
    # -> the signed-in user's id, or None (unknown, expired, or a deleted account)
    if not token:
        return None
    now = now or utcnow()
    with shared_session_scope() as db:
        session = db.get(AppSession, hash_token(token))
        if session is None:
            return None
        if session.expires_at <= now:
            db.delete(session)
            return None
        user = db.get(User, session.user_id)
        if user is None or user.deleted_at is not None:
            return None
        if now - session.last_used_at >= TOUCH_EVERY:
            session.last_used_at = now
            session.expires_at = now + SESSION_LIFETIME
            user.last_seen_at = now
        return user.id


def end_session(token: str) -> None:
    with shared_session_scope() as db:
        db.execute(delete(AppSession).where(AppSession.token_hash == hash_token(token)))


def end_all_sessions(user_id: str) -> None:
    with shared_session_scope() as db:
        db.execute(delete(AppSession).where(AppSession.user_id == user_id))
