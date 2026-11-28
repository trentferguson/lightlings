from __future__ import annotations

from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import RedirectResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from lightlings.core.account_deletion import request_deletion
from lightlings.core.config import load_config
from lightlings.core.sessions import end_all_sessions, end_session, resolve_session
from lightlings.core.signin import (
    SignInError,
    exchange_code,
    finish_signin,
    review_signin,
    start_signin,
)

# Hosted only (web/app.py mounts it in hosted mode). Not behind user_database: these
# routes are how a user gets a session in the first place.

router = APIRouter(prefix="/auth", tags=["auth"])

_bearer = HTTPBearer(auto_error=False)


def _to_app(**params: str) -> RedirectResponse:
    return RedirectResponse(
        f"{load_config().app_scheme}://auth?{urlencode(params)}",
        status_code=status.HTTP_302_FOUND,
    )


def _bad_request(exc: SignInError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST,
                         detail={"code": exc.code, "message": str(exc)})


@router.get("/start")
def auth_start(challenge: Annotated[str, Query(max_length=64)]) -> RedirectResponse:
    try:
        return RedirectResponse(start_signin(challenge), status_code=status.HTTP_302_FOUND)
    except SignInError as exc:
        raise _bad_request(exc) from exc


@router.get("/callback")
def auth_callback(
    code: Annotated[str | None, Query(max_length=512)] = None,
    state: Annotated[str | None, Query(max_length=128)] = None,
    error: Annotated[str | None, Query(max_length=128)] = None,
) -> RedirectResponse:
    # Bungie's redirect lands here in the sign-in browser; every outcome goes back to
    # the app by deep link, so the browser sheet always closes
    try:
        signed_in = finish_signin(code, state, error)
    except SignInError as exc:
        return _to_app(error=exc.code)
    return _to_app(code=signed_in.login_code)


class ExchangeRequest(BaseModel):
    code: str = Field(max_length=128)
    verifier: str = Field(max_length=128)


class ExchangeResponse(BaseModel):
    token: str


@router.post("/exchange", response_model=ExchangeResponse)
def auth_exchange(body: ExchangeRequest) -> ExchangeResponse:
    try:
        return ExchangeResponse(token=exchange_code(body.code, body.verifier))
    except SignInError as exc:
        raise _bad_request(exc) from exc


class ReviewRequest(BaseModel):
    code: str = Field(max_length=256)


@router.post("/review", response_model=ExchangeResponse)
def auth_review(body: ReviewRequest) -> ExchangeResponse:
    try:
        return ExchangeResponse(token=review_signin(body.code))
    except SignInError as exc:
        if exc.code == "unavailable":
            # Off unless LL_REVIEW_CODE is set: looks like it isn't there at all
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND) from exc
        raise _bad_request(exc) from exc


Credentials = Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]


@router.post("/signout", status_code=status.HTTP_204_NO_CONTENT)
def auth_signout(credentials: Credentials) -> Response:
    # Idempotent: signing out twice, or with a dead token, is still signed out
    if credentials:
        end_session(credentials.credentials)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("/account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(credentials: Credentials) -> Response:
    # Signed out at once; the files and the user row go in the background
    user_id = resolve_session(credentials.credentials if credentials else "")
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    request_deletion(user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/signout-all", status_code=status.HTTP_204_NO_CONTENT)
def auth_signout_all(credentials: Credentials) -> Response:
    user_id = resolve_session(credentials.credentials if credentials else "")
    if user_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not signed in")
    end_all_sessions(user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
