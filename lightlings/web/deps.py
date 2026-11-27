from __future__ import annotations

import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from lightlings.core.config import load_config
from lightlings.core.db import LOCAL_USER, user_context
from lightlings.core.db.users import open_user_database
from lightlings.core.ready import ensure_ready, is_ready
from lightlings.core.sessions import resolve_session

_bearer = HTTPBearer(auto_error=False)


def authenticate(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> str:
    # -> the user id whose data this request may touch. Two resolvers, nothing downstream
    # differs: hosted looks up a sign-in session, self-host has one user behind the
    # static LL_API_TOKEN.
    config = load_config()
    if config.hosted:
        return _hosted_user(credentials)
    expected = config.api_token
    if not expected:
        # LL_API_TOKEN unset - auth disabled (local dev)
        return LOCAL_USER

    supplied = credentials.credentials if credentials else ""
    # Constant-time compare so the token can't be guessed byte by byte from timing
    if not secrets.compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return LOCAL_USER


def _hosted_user(credentials: HTTPAuthorizationCredentials | None) -> str:
    user_id = resolve_session(credentials.credentials if credentials else "")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not signed in",
            headers={"WWW-Authenticate": "Bearer"},
        )
    open_user_database(user_id)
    return user_id


@asynccontextmanager
async def _enter(user_id: str) -> AsyncIterator[str]:
    if not is_ready(user_id):
        # Migrating or writing the catalog is blocking work: off the event loop
        await run_in_threadpool(ensure_ready, user_id)
    with user_context(user_id):
        yield user_id


async def user_database(user_id: Annotated[str, Depends(authenticate)]) -> AsyncIterator[str]:
    # Every router gets this through web/app.py's include_router() calls, so a new router
    # can't forget it. It's async on purpose: a sync dependency runs in a worker thread
    # with a *copy* of the request's context, so the user it set would never reach the
    # endpoint. Set here, in the request's own task, it does - and sync endpoints get a
    # copy that includes it.
    async with _enter(user_id):
        yield user_id


async def local_database() -> AsyncIterator[str]:
    # Self-host only, for /api/health: no auth (the Docker healthcheck has no token), the
    # one local user. Hosted health must not read user data at all.
    async with _enter(LOCAL_USER):
        yield LOCAL_USER
