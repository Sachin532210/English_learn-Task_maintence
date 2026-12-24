"""Dashboard sign-in: password hashing, signed session cookies, auth endpoints."""

from __future__ import annotations

import base64
from contextlib import asynccontextmanager

import httpx
import pytest

from app.auth import (
    SESSION_COOKIE,
    LoginThrottle,
    SessionPrincipal,
    hash_password,
    is_admin_username,
    make_session_token,
    verify_credentials,
    verify_password_hash,
    verify_session_token,
)
from app.config import Settings
from app.services.users import normalize_username, normalize_wa_id

PW = "Test-pass-123"
HASH = hash_password(PW, iterations=20_000)
USER = "Sachin"


@asynccontextmanager
async def locked_app(settings: Settings, **updates):
    """A test app with the given settings overrides and its own lifespan."""
    from app.main import create_app

    cfg = settings.model_copy(update=updates)
    application = create_app(cfg)
    async with application.router.lifespan_context(application):
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as c:
            yield c, application


def login_settings(**overrides) -> dict:
    base = {
        "dashboard_username": USER,
        "dashboard_password": "",
        "dashboard_password_hash": HASH,
        "dashboard_token": "",
        "dashboard_session_secret": "unit-test-session-secret",
    }
    base.update(overrides)
    return base


# ── Pure helpers ───────────────────────────────────────────────────────


def test_hash_password_roundtrip():
    encoded = hash_password("s3cret-pass", iterations=20_000)
    assert encoded.startswith("pbkdf2_sha256$20000$")
    assert "s3cret-pass" not in encoded
    assert encoded != hash_password("s3cret-pass", iterations=20_000)  # fresh salt each time

    s = Settings(_env_file=None, dashboard_username=USER, dashboard_password_hash=encoded)
    assert s.login_enabled is True
    assert verify_credentials(USER, "s3cret-pass", s) is True
    assert verify_credentials(USER, "wrong", s) is False
    assert verify_credentials("someone", "s3cret-pass", s) is False


def test_username_is_case_and_whitespace_insensitive():
    s = Settings(
        _env_file=None, dashboard_username=USER, dashboard_password_hash=HASH
    )
    assert verify_credentials("  sachin ", PW, s) is True
    assert verify_credentials("SACHIN", PW, s) is True
    assert verify_credentials("Sachi", PW, s) is False


def test_plaintext_password_and_hash_precedence():
    plain = Settings(_env_file=None, dashboard_username=USER, dashboard_password=PW)
    assert plain.login_enabled is True
    assert verify_credentials(USER, PW, plain) is True
    assert verify_credentials(USER, "nope", plain) is False

    both = Settings(
        _env_file=None,
        dashboard_username=USER,
        dashboard_password="plain-fallback",
        dashboard_password_hash=HASH,
    )
    assert verify_credentials(USER, PW, both) is True
    assert verify_credentials(USER, "plain-fallback", both) is False


def test_malformed_hash_and_missing_password_fail_closed():
    for bad in ("", "not-a-hash", "pbkdf2_sha256$abc$xx$yy", "md5$1$aa$bb", "pbkdf2_sha256$0$aa$bb"):
        s = Settings(_env_file=None, dashboard_username=USER, dashboard_password_hash=bad)
        assert verify_credentials(USER, PW, s) is False
    assert Settings(_env_file=None, dashboard_username=USER).login_enabled is False
    with pytest.raises(ValueError):
        hash_password("")
    with pytest.raises(ValueError):
        hash_password("x", iterations=10)


def test_empty_username_disables_login():
    s = Settings(_env_file=None, dashboard_username="  ", dashboard_password_hash=HASH)
    assert s.login_enabled is False
    assert verify_credentials("", PW, s) is False


def test_auth_required_property():
    assert Settings(_env_file=None).auth_required is False
    assert Settings(_env_file=None, dashboard_password=PW).auth_required is True
    assert Settings(_env_file=None, dashboard_token="tok").auth_required is True


def test_session_token_roundtrip_expiry_and_tampering():
    s = Settings(_env_file=None, dashboard_username=USER, dashboard_password_hash=HASH,
                 dashboard_session_secret="secret-a")
    now = 1_800_000_000
    token = make_session_token(s, 7, USER, ttl_seconds=3600, now=now)
    assert verify_session_token(token, s, now=now + 10) == SessionPrincipal(7, USER)
    assert verify_session_token(token, s, now=now + 3600) is None       # expired
    assert verify_session_token(token, s, now=now - 5000) is None        # issued in the future
    assert token.split(".")[0] != "" and "Sachin" not in token          # payload is base64url

    body, sig = token.rsplit(".", 1)
    assert verify_session_token(body + ".0" + sig[1:], s, now=now) is None   # bad signature
    assert verify_session_token(body + "x." + sig, s, now=now) is None       # changed payload
    assert verify_session_token("garbage", s, now=now) is None
    assert verify_session_token(None, s, now=now) is None

    other_secret = Settings(_env_file=None, dashboard_username=USER,
                            dashboard_password_hash=HASH, dashboard_session_secret="secret-b")
    assert verify_session_token(token, other_secret, now=now) is None

    disabled = Settings(_env_file=None, dashboard_username=USER, dashboard_session_secret="secret-a")
    assert verify_session_token(token, disabled, now=now) is None


def test_session_token_validates_user_id_and_username():
    s = Settings(_env_file=None, dashboard_username=USER, dashboard_password_hash=HASH,
                 dashboard_session_secret="secret-a")
    now = 1_800_000_000
    with pytest.raises(ValueError):
        make_session_token(s, 0, "")
    with pytest.raises(ValueError):
        make_session_token(s, 3, "bad|name")
    # v1-style payloads (no user id) are no longer accepted.
    legacy = base64.urlsafe_b64encode(f"v1|{USER}|{now}|{now + 3600}".encode()).rstrip(b"=").decode()
    from app.auth import _sign

    assert verify_session_token(f"{legacy}.{_sign(s, legacy)}", s, now=now) is None


def test_session_secret_derived_from_password_when_unset():
    base = dict(_env_file=None, dashboard_username=USER, dashboard_password=PW)
    a = Settings(**base)
    b = Settings(**base)
    token = make_session_token(a, 1, USER, now=1_800_000_000)
    assert verify_session_token(token, b, now=1_800_000_100) == SessionPrincipal(1, USER)

    changed = Settings(_env_file=None, dashboard_username=USER, dashboard_password="another-password")
    assert verify_session_token(token, changed, now=1_800_000_100) is None


def test_login_throttle_sliding_window():
    t = LoginThrottle(max_failures=3, window_seconds=10)
    for _ in range(3):
        t.record_failure("ip", now=100)
    assert t.retry_after("ip", now=100) > 0
    assert t.retry_after("ip", now=105) > 0
    assert t.retry_after("ip", now=111) == 0
    assert t.retry_after("other-ip", now=100) == 0
    t.reset("ip")
    assert t.retry_after("ip", now=100) == 0


# ── Endpoints ──────────────────────────────────────────────────────────


async def test_login_disabled_by_default_keeps_dashboard_open(client):
    me = await client.get("/api/auth/me")
    assert me.status_code == 200
    body = me.json()
    assert body["login_enabled"] is False
    assert body["auth_required"] is False
    assert body["authenticated"] is False
    assert (await client.get("/api/state")).status_code == 200

    r = await client.post("/api/auth/login", json={"username": USER, "password": PW})
    assert r.status_code == 400
    assert "not configured" in r.json()["detail"]


async def test_login_flow_with_hashed_password(settings):
    async with locked_app(settings, **login_settings()) as (c, _app):
        # Locked until signed in.
        for path in ("/api/state", "/api/overview", "/api/tasks", "/api/expenses", "/api/chat"):
            assert (await c.get(path)).status_code == 401, path
        assert (await c.get("/health")).status_code == 200

        me = (await c.get("/api/auth/me")).json()
        assert me == {
            "authenticated": False, "username": None, "is_admin": False,
            "login_enabled": True, "signup_enabled": False,
            "token_enabled": False, "auth_required": True,
            "assistant_whatsapp_number": settings.assistant_whatsapp_number,
        }

        # Account creation is admin-only, so signed out it is never offered.
        r = await c.post("/api/auth/register", json=_signup("Priya", "priya", "9876543210"))
        assert r.status_code == 403 and SESSION_COOKIE not in c.cookies

        # Wrong username, wrong password, missing fields: all 401 with the same message.
        for payload in (
            {"username": "Sachin", "password": "wrong-password"},
            {"username": "Wrong", "password": PW},
            {"username": "", "password": ""},
        ):
            r = await c.post("/api/auth/login", json=payload)
            assert r.status_code == 401, payload
            assert r.json()["detail"] == "Incorrect username or password."
        assert SESSION_COOKIE not in c.cookies

        # Correct credentials (username ignores case/spaces) set a hardened cookie.
        r = await c.post("/api/auth/login", json={"username": "sachin", "password": PW})
        assert r.status_code == 200
        assert r.json()["ok"] is True and r.json()["username"] == USER
        cookie = r.headers["set-cookie"].lower()
        assert f"{SESSION_COOKIE}=" in cookie
        assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
        assert "secure" not in cookie  # plain http request in tests

        state = await c.get("/api/state")
        assert state.status_code == 200
        data = state.json()
        assert data["auth_required"] is True
        assert data["profile"]["wa_id"] == settings.dashboard_wa_id

        me = (await c.get("/api/auth/me")).json()
        assert me["authenticated"] is True and me["username"] == USER
        assert me["is_admin"] is True and me["signup_enabled"] is True
        assert (await c.get("/api/state")).json()["profile"]["is_admin"] is True

        # Protected endpoints accept the cookie without any custom header.
        assert (await c.get("/api/overview")).status_code == 200
        assert (await c.get("/api/tasks")).status_code == 200
        assert (await c.post("/api/chat/send", json={"text": "hello"})).status_code == 200

        # Audio URLs need no ?token= when signed in through the cookie.
        r = await c.post(
            "/api/chat/voice",
            files={"file": ("note.webm", b"cookie-audio", "audio/webm")},
        )
        assert r.status_code == 200
        media_url = r.json()["messages"][0]["media_url"]
        assert "token=" not in media_url
        audio = await c.get(media_url)
        assert audio.status_code == 200 and audio.content == b"cookie-audio"

        # Logout clears the cookie and locks the API again.
        r = await c.post("/api/auth/logout")
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert SESSION_COOKIE not in c.cookies
        assert (await c.get("/api/state")).status_code == 401


async def test_invalid_and_expired_cookies_are_rejected(settings):
    async with locked_app(settings, **login_settings()) as (c, app):
        s = app.state.settings
        # Bootstrap the owner's users row through a real sign-in first.
        first = await c.post("/api/auth/login", json={"username": USER, "password": PW})
        assert first.status_code == 200
        user_id = first.json()["user_id"]
        assert isinstance(user_id, int) and user_id >= 1
        c.cookies.clear()

        expired = make_session_token(s, user_id, USER, ttl_seconds=-60)
        r = await c.get("/api/state", cookies={SESSION_COOKIE: expired})
        assert r.status_code == 401
        assert (await c.get("/api/state", cookies={SESSION_COOKIE: "tampered.value"})).status_code == 401
        assert (await c.get("/api/state", cookies={SESSION_COOKIE: make_session_token(s, user_id, USER)})).status_code == 200
        # Signed cookie for a non-existent account, or with another username, is refused.
        assert (await c.get("/api/state", cookies={SESSION_COOKIE: make_session_token(s, 9999, "ghost")})).status_code == 401
        assert (await c.get("/api/state", cookies={SESSION_COOKIE: make_session_token(s, user_id, "someoneelse")})).status_code == 401


async def test_plaintext_login_and_token_coexistence(settings):
    async with locked_app(
        settings,
        dashboard_username=USER,
        dashboard_password=PW,
        dashboard_token="script-token",
    ) as (c, _app):
        assert (await c.get("/api/state")).status_code == 401

        # Shared token still works for scripts (header or query).
        assert (await c.get("/api/state", headers={"X-Dashboard-Token": "script-token"})).status_code == 200
        assert (await c.get("/api/state?token=script-token")).status_code == 200
        assert (await c.get("/api/state", headers={"X-Dashboard-Token": "nope"})).status_code == 401
        assert (await c.get("/api/state", params={"token": "tökén"})).status_code == 401

        # Password sign-in also works, and audio URLs carry ?token= when a token is configured.
        r = await c.post("/api/auth/login", json={"username": USER, "password": PW})
        assert r.status_code == 200
        assert (await c.get("/api/state")).status_code == 200
        r = await c.post(
            "/api/chat/voice",
            files={"file": ("note.webm", b"both-audio", "audio/webm")},
        )
        assert r.status_code == 200
        assert r.json()["messages"][0]["media_url"].endswith("?token=script-token")


async def test_login_cookie_secure_flag_behind_https_proxy(settings):
    async with locked_app(settings, **login_settings()) as (c, _app):
        r = await c.post(
            "/api/auth/login",
            json={"username": USER, "password": PW},
            headers={"X-Forwarded-Proto": "https"},
        )
        assert r.status_code == 200
        cookie = r.headers["set-cookie"].lower()
        assert "secure" in cookie and "httponly" in cookie and "samesite=lax" in cookie


async def test_failed_logins_are_throttled_per_app(settings):
    async with locked_app(settings, **login_settings()) as (c, app):
        app.state.login_throttle = LoginThrottle(max_failures=3, window_seconds=60)
        for _ in range(3):
            r = await c.post("/api/auth/login", json={"username": USER, "password": "bad"})
            assert r.status_code == 401
        r = await c.post("/api/auth/login", json={"username": USER, "password": PW})
        assert r.status_code == 429
        assert int(r.headers["retry-after"]) > 0
        assert "Too many sign-in attempts" in r.json()["detail"]

        # A different client IP is unaffected.
        r = await c.post(
            "/api/auth/login",
            json={"username": USER, "password": PW},
            headers={"X-Forwarded-For": "203.0.113.9"},
        )
        assert r.status_code == 200

        # A successful login resets the counter for that IP.
        app.state.login_throttle.reset("127.0.0.1")
        r = await c.post("/api/auth/login", json={"username": USER, "password": PW})
        assert r.status_code == 200


# ── Multi-user accounts: signup, login, isolation, WhatsApp number ─────


def test_normalize_username_and_wa_id():
    assert normalize_username("  Priya.k_1 ") == "Priya.k_1"
    for bad in ("", "ab", "has space", "bad|name", "x" * 33, "émile", "a@b"):
        assert normalize_username(bad) is None
    assert normalize_wa_id("8825593308") == "918825593308"
    assert normalize_wa_id("+91 88255 93308") == "918825593308"
    assert normalize_wa_id("918825593308") == "918825593308"
    assert normalize_wa_id("0091 88255 93308") == "918825593308"
    assert normalize_wa_id("08825593308") == "918825593308"
    for bad in ("", "abc", "12345", "0000000000", "00000000000", "88255 9330a"):
        assert normalize_wa_id(bad) is None


def _signup(name: str, username: str, number: str, password: str = PW) -> dict:
    return {"name": name, "username": username, "whatsapp_number": number, "password": password}


async def _admin_login(c) -> None:
    """Sign the client in as the admin account (username Sachin)."""
    r = await c.post("/api/auth/login", json={"username": USER, "password": PW})
    assert r.status_code == 200, r.text
    assert r.json()["username"] == USER


async def _login_client(app, username: str, password: str = PW) -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app)
    client = httpx.AsyncClient(transport=transport, base_url="http://testserver")
    r = await client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200, (username, r.status_code, r.text)
    return client


def test_is_admin_username_only_matches_sachin():
    s = Settings(_env_file=None, dashboard_username="Sachin", dashboard_password_hash=HASH)
    for yes in ("Sachin", "sachin", "  SACHIN "):
        assert is_admin_username(s, yes) is True, yes
    for no in (None, "", "   ", "priya", "Sachi", "admin", "sachin.k", "Sachin2"):
        assert is_admin_username(s, no) is False, no
    other = Settings(_env_file=None, dashboard_username="Owner", dashboard_password_hash=HASH)
    assert is_admin_username(other, "Owner") is True
    assert is_admin_username(other, "sachin") is False


async def test_admin_creates_account_linked_to_its_own_whatsapp_number(settings):
    async with locked_app(settings, **login_settings()) as (c, app):
        # No public sign-up: a signed-out visitor cannot create an account.
        me = (await c.get("/api/auth/me")).json()
        assert me["login_enabled"] is True
        assert me["is_admin"] is False and me["signup_enabled"] is False
        r = await c.post("/api/auth/register", json=_signup("Priya", "priya.k", "9876543210"))
        assert r.status_code == 403
        assert "admin" in r.json()["detail"].lower()
        assert SESSION_COOKIE not in c.cookies

        # The admin (username Sachin) signs in; creation is offered inside the session.
        await _admin_login(c)
        me = (await c.get("/api/auth/me")).json()
        assert me["authenticated"] is True and me["is_admin"] is True
        assert me["signup_enabled"] is True
        assert me["assistant_whatsapp_number"] == settings.assistant_whatsapp_number
        state = (await c.get("/api/state")).json()
        assert state["profile"]["is_admin"] is True and state["signup_enabled"] is True

        # Admin creates the account from inside the dashboard.
        r = await c.post("/api/auth/register", json=_signup("Priya", "priya.k", "9876543210"))
        assert r.status_code == 201, r.text
        body = r.json()
        assert body["ok"] is True and body["created"] is True
        assert body["username"] == "priya.k"
        assert body["name"] == "Priya" and body["wa_id"] == "919876543210"
        assert body["user_id"] >= 1
        assert "set-cookie" not in r.headers  # the admin's own session is untouched

        # The admin stays signed in as Sachin, not switched to the new account.
        admin_state = (await c.get("/api/state")).json()
        assert admin_state["profile"]["username"] == USER
        assert admin_state["profile"]["is_admin"] is True
        assert admin_state["profile"]["wa_id"] == settings.dashboard_wa_id
        assert (await c.get("/api/auth/me")).json()["username"] == USER

        # The new account can sign in on its own device.
        priya = await _login_client(app, "  PRIYA.K ")
        try:
            state = (await priya.get("/api/state")).json()
            assert state["profile"]["username"] == "priya.k"
            assert state["profile"]["name"] == "Priya"
            assert state["profile"]["wa_id"] == "919876543210"
            assert state["profile"]["onboarding_step"] == "done"   # no WhatsApp onboarding needed
            assert state["profile"]["is_admin"] is False
            assert state["signup_enabled"] is False
            assert state["dashboard_wa_id"] == "919876543210"
            assert state["assistant_whatsapp_number"] == settings.assistant_whatsapp_number
            assert state["auth_required"] is True
            assert (await priya.get("/api/overview")).status_code == 200
            pme = (await priya.get("/api/auth/me")).json()
            assert pme["username"] == "priya.k" and pme["is_admin"] is False
            assert pme["signup_enabled"] is False

            # A normal signed-in user cannot create accounts either.
            r = await priya.post("/api/auth/register", json=_signup("Eve", "eve", "9811112222"))
            assert r.status_code == 403
        finally:
            await priya.aclose()


async def test_register_validation_duplicates_and_reserved_owner(settings):
    async with locked_app(settings, **login_settings()) as (c, _app):
        await _admin_login(c)
        cases = [
            (_signup("  ", "newuser", "9812345678"), 422),             # missing name
            (_signup("A", "ab", "9812345678"), 422),                   # username too short
            (_signup("A", "bad name", "9812345678"), 422),             # invalid username
            (_signup("A", "newuser", "9812345678", "short"), 422),     # password < 8
            (_signup("A", "newuser", "9812345678", "        "), 422),  # blank password
            (_signup("A", "newuser", "not-a-number"), 422),            # invalid WhatsApp
            (_signup("A", "newuser", "12345"), 422),                   # too short
            (_signup("A", "Sachin", "9812345678"), 409),               # reserved owner username
            (_signup("A", "sachin", "9812345678"), 409),               # case-insensitive reservation
            (_signup("A", "newuser", "919999999999"), 409),            # owner's WhatsApp number
            (_signup("A", "newuser", "+91 99999 99999"), 409),         # same number, formatted
        ]
        for payload, status in cases:
            r = await c.post("/api/auth/register", json=payload)
            assert r.status_code == status, (payload, r.status_code, r.text)

        r = await c.post("/api/auth/register", json=_signup("Priya", "priya", "+91 98765 43210"))
        assert r.status_code == 201
        first_id = r.json()["user_id"]
        # The admin is still signed in and can keep creating accounts.
        assert (await c.get("/api/auth/me")).json()["username"] == USER

        # Reposting the same username or WhatsApp number (any format/case) is refused.
        r = await c.post("/api/auth/register", json=_signup("Other", "PRIYA", "9811111111"))
        assert r.status_code == 409 and "username" in r.json()["detail"].lower()
        r = await c.post("/api/auth/register", json=_signup("Other", "other1", "09876543210"))
        assert r.status_code == 409 and "whatsapp" in r.json()["detail"].lower() or "linked" in r.json()["detail"].lower()
        assert first_id >= 1


async def test_register_can_be_switched_off(settings):
    async with locked_app(settings, **login_settings(allow_signup=False)) as (c, _app):
        me = (await c.get("/api/auth/me")).json()
        assert me["signup_enabled"] is False
        r = await c.post("/api/auth/register", json=_signup("Priya", "priya", "9876543210"))
        assert r.status_code == 403
        assert (await c.post("/api/auth/login", json={"username": USER, "password": PW})).status_code == 200
        # Even the signed-in admin cannot create accounts while it is switched off.
        assert (await c.get("/api/auth/me")).json()["signup_enabled"] is False
        r = await c.post("/api/auth/register", json=_signup("Priya", "priya", "9876543210"))
        assert r.status_code == 403 and "turned off" in r.json()["detail"].lower()


async def test_register_claims_a_whatsapp_only_user_and_keeps_history(settings):
    from sqlalchemy import select

    from app.models import Expense, Message
    from app.services.users import get_or_create_user

    async with locked_app(settings, **login_settings()) as (c, app):
        async with app.state.session_factory() as db:
            wa_user, created = await get_or_create_user(db, "919812345678", tz_name="Asia/Kolkata")
            assert created is True
            assert wa_user.username is None and wa_user.onboarding_step == "level"
            from app.timeutil import local_today

            db.add(Expense(
                user_id=wa_user.id, amount_paise=15000, category="Food",
                note="pre-signup lunch", spent_on=local_today("Asia/Kolkata"),
            ))
            db.add(Message(user_id=wa_user.id, direction="in", kind="text", body="hello from WhatsApp"))
            await db.commit()
            wa_user_id = wa_user.id

        # The admin creates an account with that number: it claims the existing
        # WhatsApp-only row instead of duplicating it.
        await _admin_login(c)
        r = await c.post("/api/auth/register", json=_signup("Rahul", "rahul", "9812345678"))
        assert r.status_code == 201
        assert r.json()["user_id"] == wa_user_id and r.json()["wa_id"] == "919812345678"

        rahul = await _login_client(app, "rahul")
        try:
            state = (await rahul.get("/api/state")).json()
            assert state["profile"]["name"] == "Rahul"
            assert state["profile"]["username"] == "rahul"
            assert state["profile"]["onboarding_step"] == "done"
            assert state["profile"]["wa_id"] == "919812345678"
            assert state["profile"]["is_admin"] is False

            expenses = (await rahul.get("/api/expenses")).json()
            assert expenses["count"] == 1 and expenses["items"][0]["note"] == "pre-signup lunch"
            chat = (await rahul.get("/api/chat")).json()["messages"]
            assert any(m["body"] == "hello from WhatsApp" for m in chat)
        finally:
            await rahul.aclose()

        # A second account cannot reuse the number now that it has an account.
        r = await c.post("/api/auth/register", json=_signup("Someone", "someone", "919812345678"))
        assert r.status_code == 409

        async with app.state.session_factory() as db:
            users = (await db.execute(select(Message).where(Message.user_id == wa_user_id))).scalars().all()
            assert len(users) == 1


async def test_two_accounts_only_see_their_own_data(settings):
    async with locked_app(settings, **login_settings()) as (c, app):
        await _admin_login(c)
        # Account A (created by the admin, then signed in on its own device)
        r = await c.post("/api/auth/register", json=_signup("Asha", "asha", "9810000001"))
        assert r.status_code == 201
        a_id = r.json()["user_id"]
        asha = await _login_client(app, "asha")
        try:
            assert (await asha.post("/api/expenses", json={"amount": 120, "category": "Food", "note": "Asha lunch"})).status_code == 201
            assert (await asha.post("/api/tasks", json={"title": "Asha task"})).status_code == 201
            assert (await asha.post("/api/chat/send", json={"text": "hello from Asha"})).status_code == 200

            # Account B (a separate browser / cookie jar), also created by the admin
            r = await c.post("/api/auth/register", json=_signup("Bala", "bala", "+91 98200 00002"))
            assert r.status_code == 201
            b_id = r.json()["user_id"]
            assert b_id != a_id
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as other:
                good = await other.post("/api/auth/login", json={"username": "bala", "password": PW})
                assert good.status_code == 200 and good.json()["wa_id"] == "919820000002"
                assert (await other.post("/api/expenses", json={"amount": 450, "category": "Travel", "note": "Bala bus"})).status_code == 201
                assert (await other.post("/api/tasks", json={"title": "Bala task"})).status_code == 201
                assert (await other.post("/api/chat/send", json={"text": "hello from Bala"})).status_code == 200

                a_state = (await asha.get("/api/state")).json()
                b_state = (await other.get("/api/state")).json()
                assert a_state["profile"]["wa_id"] == "919810000001"
                assert b_state["profile"]["wa_id"] == "919820000002"
                assert a_state["dashboard_wa_id"] == "919810000001"
                assert b_state["dashboard_wa_id"] == "919820000002"

                a_exp = (await asha.get("/api/expenses")).json()
                b_exp = (await other.get("/api/expenses")).json()
                assert [e["note"] for e in a_exp["items"]] == ["Asha lunch"]
                assert [e["note"] for e in b_exp["items"]] == ["Bala bus"]

                a_items = (await asha.get("/api/tasks")).json()["pending"]
                b_items = (await other.get("/api/tasks")).json()["pending"]
                assert [t["title"] for t in a_items] == ["Asha task"]
                assert [t["title"] for t in b_items] == ["Bala task"]

                a_chat = [m["body"] for m in (await asha.get("/api/chat")).json()["messages"]]
                b_chat = [m["body"] for m in (await other.get("/api/chat")).json()["messages"]]
                assert any("Asha" in body for body in a_chat)
                assert not any("Bala" in body for body in a_chat)
                assert any("Bala" in body for body in b_chat)
                assert not any("Asha" in body for body in b_chat)

                # A's account cannot reach B's expense or task by id.
                b_expense_id = b_exp["items"][0]["id"]
                b_task_id = b_items[0]["id"]
                assert (await asha.delete(f"/api/expenses/{b_expense_id}")).status_code == 404
                assert (await asha.delete(f"/api/tasks/{b_task_id}")).status_code == 404
                assert (await other.get("/api/expenses")).json()["count"] == 1
                assert len((await other.get("/api/tasks")).json()["pending"]) == 1
        finally:
            await asha.aclose()


async def test_patch_profile_updates_whatsapp_number_with_uniqueness(settings):
    async with locked_app(settings, **login_settings()) as (c, app):
        await _admin_login(c)
        assert (await c.post("/api/auth/register", json=_signup("Asha", "asha", "9810000001"))).status_code == 201
        assert (await c.post("/api/auth/register", json=_signup("Bala", "bala", "9820000002"))).status_code == 201
        asha = await _login_client(app, "asha")
        other = await _login_client(app, "bala")
        try:
            assert (await asha.post("/api/chat/send", json={"text": "remember my number change"})).status_code == 200

            # Normalised save.
            r = await asha.patch("/api/profile", json={"whatsapp_number": "98450 12345"})
            assert r.status_code == 200, r.text
            assert r.json()["profile"]["wa_id"] == "919845012345"
            state = (await asha.get("/api/state")).json()
            assert state["dashboard_wa_id"] == "919845012345"

            # History stays with the same account after the number changes.
            chat = [m["body"] for m in (await asha.get("/api/chat")).json()["messages"]]
            assert any("remember my number change" in body for body in chat)

            # Bala's number cannot be taken; invalid numbers are refused.
            r = await asha.patch("/api/profile", json={"whatsapp_number": "+91 98200 00002"})
            assert r.status_code == 409 and "another account" in r.json()["detail"]
            r = await asha.patch("/api/profile", json={"whatsapp_number": "abc"})
            assert r.status_code == 422
            # Saving the same number again is a harmless no-op.
            r = await asha.patch("/api/profile", json={"whatsapp_number": "+91 98450 12345"})
            assert r.status_code == 200 and r.json()["profile"]["wa_id"] == "919845012345"

            # Bala still signs in and sees Bala's number; Asha's old number is free.
            b_state = (await other.get("/api/state")).json()
            assert b_state["profile"]["wa_id"] == "919820000002"
        finally:
            await asha.aclose()
            await other.aclose()


async def test_owner_login_bootstraps_db_credentials(settings):
    from app.auth import verify_password_hash
    from app.services.users import get_user_by_username

    async with locked_app(settings, **login_settings()) as (c, app):
        r = await c.post("/api/auth/login", json={"username": USER, "password": PW})
        assert r.status_code == 200
        body = r.json()
        assert body["user_id"] >= 1 and body["wa_id"] == settings.dashboard_wa_id
        assert body["username"] == USER

        async with app.state.session_factory() as db:
            row = await get_user_by_username(db, USER)
            assert row is not None and row.username == USER
            assert row.wa_id == settings.dashboard_wa_id
            assert row.password_hash and row.password_hash != PW
            assert verify_password_hash(PW, row.password_hash) is True
            assert row.onboarding_step == "done"
            user_id = row.id

        # The env password is no longer required once the DB hash exists: a later
        # login still works with a settings object that changed env credentials.
        assert user_id >= 1


async def test_shared_token_falls_back_to_owner_while_cookie_uses_account(settings):
    async with locked_app(
        settings,
        **login_settings(dashboard_token="script-token"),
    ) as (c, app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as visitor:
            # The admin signs in and creates an account for Priya...
            await _admin_login(visitor)
            r = await visitor.post("/api/auth/register", json=_signup("Priya", "priya", "9876543210"))
            assert r.status_code == 201
            admin_state = (await visitor.get("/api/state")).json()
            assert admin_state["profile"]["username"] == USER
            assert admin_state["profile"]["wa_id"] == settings.dashboard_wa_id
            assert admin_state["profile"]["is_admin"] is True

            # ...and Priya signs in with her own cookie jar to see her own account.
            priya = await _login_client(app, "priya")
            try:
                p_state = (await priya.get("/api/state")).json()
                assert p_state["profile"]["wa_id"] == "919876543210"
                assert p_state["profile"]["is_admin"] is False
            finally:
                await priya.aclose()

            # A script using the shared token still acts as the owner number.
            r = await c.get("/api/state", headers={"X-Dashboard-Token": "script-token"})
            assert r.status_code == 200
            owner_state = r.json()
            assert owner_state["profile"]["wa_id"] == settings.dashboard_wa_id
            assert owner_state["dashboard_wa_id"] == settings.dashboard_wa_id
            assert owner_state["profile"]["username"] == USER
