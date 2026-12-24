"""Dashboard sign-in endpoints: /api/auth/me, /login, /register, /logout.

These routes live outside the token-protected /api router (you can't sign in
behind the lock). Accounts live in the ``users`` table: username + PBKDF2
password hash + the WhatsApp number linked to the account. On success a
signed, HttpOnly session cookie is set; the dashboard then calls the normal
/api endpoints with that cookie.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import (
    SESSION_COOKIE,
    clear_session_cookie,
    hash_password,
    is_admin_username,
    make_session_token,
    set_session_cookie,
    verify_credentials,
    verify_password_hash,
    verify_session_token,
)
from app.models import User
from app.services.users import (
    get_or_create_user,
    get_user_by_wa_id,
    get_user_by_username,
    normalize_wa_id,
    normalize_username,
)

log = logging.getLogger("saish.auth")

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    username: str = Field(default="", max_length=120)
    password: str = Field(default="", max_length=256)


class RegisterIn(BaseModel):
    name: str = Field(default="", max_length=120)
    username: str = Field(default="", max_length=64)
    whatsapp_number: str = Field(default="", max_length=40)
    password: str = Field(default="", max_length=256)


async def get_session(request: Request):
    async with request.app.state.session_factory() as session:
        yield session


def _client_key(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded
    return request.client.host if request.client else "unknown"


def _session_payload(settings, user: User) -> dict:
    return {
        "ok": True,
        "user_id": user.id,
        "username": user.username,
        "name": user.name,
        "wa_id": user.wa_id,
        "expires_in": int(settings.dashboard_session_days * 86_400),
    }


async def _bootstrap_env_owner(session: AsyncSession, settings) -> User:
    """Attach the .env owner credentials to the owner's users row (first sign-in)."""
    user, _created = await get_or_create_user(
        session, settings.dashboard_wa_id, tz_name=settings.default_tz
    )
    if not user.username and settings.dashboard_username.strip():
        user.username = settings.dashboard_username.strip()
    if not user.password_hash:
        user.password_hash = settings.dashboard_password_hash or hash_password(
            settings.dashboard_password
        )
    user.onboarding_step = "done"
    await session.commit()
    return user


@router.get("/me")
async def auth_me(request: Request):
    """Tell the dashboard whether it is signed in and which sign-in methods are on."""
    settings = request.app.state.settings
    principal = verify_session_token(request.cookies.get(SESSION_COOKIE), settings)
    is_admin = bool(principal is not None and is_admin_username(settings, principal.username))
    return {
        "authenticated": principal is not None,
        "username": principal.username if principal else None,
        "is_admin": is_admin,
        "login_enabled": settings.login_enabled,
        # Account creation is an admin-only action inside the signed-in dashboard.
        "signup_enabled": bool(settings.signup_enabled and is_admin),
        "token_enabled": bool(settings.dashboard_token),
        "auth_required": settings.auth_required,
        "assistant_whatsapp_number": settings.assistant_whatsapp_number,
    }


@router.post("/login")
async def login(
    payload: LoginIn,
    request: Request,
    response: Response,
    session: AsyncSession = Depends(get_session),
):
    settings = request.app.state.settings
    if not settings.login_enabled:
        raise HTTPException(
            status_code=400,
            detail=(
                "Password sign-in is not configured. Set DASHBOARD_USERNAME and "
                "DASHBOARD_PASSWORD (or DASHBOARD_PASSWORD_HASH) in .env and restart."
            ),
        )

    throttle = request.app.state.login_throttle
    key = _client_key(request)
    wait = throttle.retry_after(key)
    if wait > 0:
        raise HTTPException(
            status_code=429,
            detail=f"Too many sign-in attempts. Try again in {wait} seconds.",
            headers={"Retry-After": str(wait)},
        )

    username = (payload.username or "").strip()
    password = payload.password or ""
    user = await get_user_by_username(session, username)
    ok = False
    if user is not None and user.password_hash and verify_password_hash(password, user.password_hash):
        ok = True
    elif (
        user is not None
        and not user.password_hash
        and user.wa_id == settings.dashboard_wa_id
        and verify_credentials(payload.username, password, settings)
    ):
        # Owner row exists but the env credentials were never attached to it yet.
        user.password_hash = settings.dashboard_password_hash or hash_password(
            settings.dashboard_password
        )
        user.onboarding_step = "done"
        await session.commit()
        ok = True
    elif user is None and verify_credentials(payload.username, password, settings):
        # First sign-in with the owner credentials from .env.
        user = await _bootstrap_env_owner(session, settings)
        ok = True

    if not ok or user is None or not user.username:
        throttle.record_failure(key)
        log.warning("Failed dashboard sign-in from %s", key)
        raise HTTPException(status_code=401, detail="Incorrect username or password.")

    throttle.reset(key)
    token = make_session_token(settings, user.id, user.username)
    set_session_cookie(response, request, settings, token)
    log.info("Dashboard sign-in: %s", user.username)
    return _session_payload(settings, user)


@router.post("/register", status_code=201)
async def register(
    payload: RegisterIn,
    request: Request,
    session: AsyncSession = Depends(get_session),
):
    """Admin-only: create a dashboard account linked to a WhatsApp number.

    Must be called from inside the signed-in admin session (username
    ``Sachin``). The new account is *not* signed in — the admin keeps their
    own session and can keep creating accounts.
    """
    settings = request.app.state.settings
    if not settings.login_enabled:
        raise HTTPException(
            status_code=400,
            detail=(
                "Account creation is not available because sign-in is not configured. "
                "Set DASHBOARD_USERNAME and DASHBOARD_PASSWORD_HASH in .env and restart."
            ),
        )
    principal = verify_session_token(request.cookies.get(SESSION_COOKIE), settings)
    if principal is None or not is_admin_username(settings, principal.username):
        raise HTTPException(
            status_code=403,
            detail="Only the admin can create accounts. Sign in as the admin (Sachin) first.",
        )
    if not settings.allow_signup:
        raise HTTPException(status_code=403, detail="Account creation is turned off.")

    name = (payload.name or "").strip()[:80]
    if not name:
        raise HTTPException(status_code=422, detail="Please enter your name.")

    username = normalize_username(payload.username)
    if username is None:
        raise HTTPException(
            status_code=422,
            detail="Username must be 3-32 characters: letters, numbers, dots, dashes or underscores.",
        )
    owner_name = settings.dashboard_username.strip()
    if owner_name and username.casefold() == owner_name.casefold():
        raise HTTPException(
            status_code=409, detail="That username is reserved. Please choose another one."
        )

    password = payload.password or ""
    if len(password) < 8 or not password.strip():
        raise HTTPException(status_code=422, detail="Password must be at least 8 characters.")

    wa_id = normalize_wa_id(payload.whatsapp_number)
    if wa_id is None:
        raise HTTPException(
            status_code=422,
            detail="Enter a valid WhatsApp number with country code, e.g. 919876543210.",
        )

    if await get_user_by_username(session, username) is not None:
        raise HTTPException(status_code=409, detail="That username is already taken.")

    if wa_id == settings.dashboard_wa_id:
        # The owner's own WhatsApp number is bound to the .env sign-in account;
        # it can never be claimed through public signup.
        raise HTTPException(
            status_code=409, detail="That WhatsApp number is reserved. Please use another number."
        )

    existing = await get_user_by_wa_id(session, wa_id)
    if existing is not None and existing.username:
        raise HTTPException(
            status_code=409, detail="That WhatsApp number is already linked to another account."
        )

    password_hash = hash_password(password)
    if existing is not None:
        # A WhatsApp-only user (they messaged SAISH before signing up): claim it
        # so their chat history, streak and reminders carry over.
        user = existing
        user.username = username
        user.password_hash = password_hash
        user.name = name
        if user.level not in ("beginner", "intermediate", "advanced"):
            user.level = "intermediate"
        user.onboarding_step = "done"
    else:
        user, _created = await get_or_create_user(
            session, wa_id, tz_name=settings.default_tz, name=name
        )
        user.username = username
        user.password_hash = password_hash
        user.level = "intermediate"
        user.onboarding_step = "done"

    try:
        await session.commit()
    except IntegrityError:
        await session.rollback()
        raise HTTPException(
            status_code=409, detail="That username or WhatsApp number is already registered."
        )

    log.info("Admin %s created SAISH account: %s (+%s)", principal.username, user.username, user.wa_id)
    return {
        **_session_payload(settings, user),
        "created": True,
    }


@router.post("/logout")
async def logout(request: Request, response: Response):
    clear_session_cookie(response, request)
    return {"ok": True}
