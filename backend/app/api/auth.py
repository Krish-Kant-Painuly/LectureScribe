"""Account registration, sign-in, session inspection, and sign-out."""

from __future__ import annotations

import sqlite3
import hashlib
import time
from typing import Any

from fastapi import APIRouter, Depends, Request, Response

from app import database, storage
from app.auth import hash_password, new_session_token, verify_password
from app.config import settings
from app.errors import AccountConflict, AuthenticationRequired, InvalidCredentials, LoginRateLimited
from app.schemas import AccountResponse, LoginRequest, RegisterRequest

router = APIRouter(prefix="/api/auth", tags=["auth"])
COOKIE_NAME = "lecturescribe_session"
DUMMY_PASSWORD_HASH = hash_password("invalid-login-timing-placeholder")


def _account(row: Any) -> AccountResponse:
    return AccountResponse(id=row["id"], username=row["username"], email=row["email"])


def _set_session(response: Response, user_id: int) -> None:
    token = new_session_token()
    lifetime = max(1, settings.AUTH_SESSION_DAYS) * 24 * 60 * 60
    database.create_session(database.token_digest(token), user_id, int(time.time()) + lifetime)
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=lifetime,
        httponly=True,
        secure=settings.AUTH_COOKIE_SECURE,
        samesite="lax",
        path="/",
    )


def current_user(request: Request) -> dict[str, Any]:
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise AuthenticationRequired()
    row = database.find_session_user(database.token_digest(token))
    if not row:
        raise AuthenticationRequired("Your session has expired. Please sign in again.")
    return dict(row)


@router.post("/register", response_model=AccountResponse, status_code=201)
def register(payload: RegisterRequest, response: Response) -> AccountResponse:
    email = payload.email.lower()
    try:
        user, is_first = database.create_user(payload.username, email, hash_password(payload.password))
    except sqlite3.IntegrityError as exc:
        raise AccountConflict() from exc

    if is_first:
        legacy_ids = [job.job_id for job in storage.list_statuses(limit=10_000)]
        database.claim_legacy_jobs(user["id"], legacy_ids)
    _set_session(response, user["id"])
    return _account(user)


@router.post("/login", response_model=AccountResponse)
def login(payload: LoginRequest, request: Request, response: Response) -> AccountResponse:
    remote_host = request.client.host if request.client else "unknown"
    attempt_key = hashlib.sha256(f"{payload.email.lower()}\0{remote_host}".encode("utf-8")).hexdigest()
    if database.login_failures(attempt_key) >= 8:
        raise LoginRateLimited()
    user = database.find_user_by_email(payload.email.lower())
    valid_password = verify_password(payload.password, user["password_hash"] if user else DUMMY_PASSWORD_HASH)
    if not user or not valid_password:
        database.record_login_failure(attempt_key)
        raise InvalidCredentials()
    database.clear_login_failures(attempt_key)
    _set_session(response, user["id"])
    return _account(user)


@router.get("/me", response_model=AccountResponse)
def me(user: dict[str, Any] = Depends(current_user)) -> AccountResponse:
    return AccountResponse(**user)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response) -> Response:
    token = request.cookies.get(COOKIE_NAME)
    if token:
        database.delete_session(database.token_digest(token))
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True, secure=settings.AUTH_COOKIE_SECURE, samesite="lax")
    response.status_code = 204
    return response
