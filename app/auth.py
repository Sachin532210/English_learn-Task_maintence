"""Dashboard sign-in: password hashing, signed session cookies and login throttling.

Only the standard library is used. Each dashboard account stores a
PBKDF2-HMAC-SHA256 hash on its ``users`` row. The owner credentials in
``.env`` (``DASHBOARD_USERNAME`` + ``DASHBOARD_PASSWORD_HASH``) bootstrap the
owner's account on first sign-in; a plain ``DASHBOARD_PASSWORD`` also works for
quick local setups.

Sessions are stateless, HMAC-signed cookies (version 2, carrying the user id)
with an expiry - no session table is needed. Logging out clears the cookie;
changing the password (or ``DASHBOARD_SESSION_SECRET``) invalidates every
existing session.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Any

from app.config import Settings

SESSION_COOKIE = "saish_session"
_HASH_PREFIX = "pbkdf2_sha256"
DEFAULT_ITERATIONS = 260_000
_DUMMY_HASH = (
    "pbkdf2_sha256$260000$AAAAAAAAAAAAAAAAAAAAAA$"
    "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
)


# ── Passwords ──────────────────────────────────────────────────────────


def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str, *, iterations: int = DEFAULT_ITERATIONS) -> str:
    """Return ``pbkdf2_sha256$<iterations>$<salt>$<hash>`` for a password."""
    if not password:
        raise ValueError("password must not be empty")
    if iterations < 10_000:
        raise ValueError("iterations must be at least 10000")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return "$".join([_HASH_PREFIX, str(iterations), _b64e(salt), _b64e(digest)])


def _verify_hash(password: str, encoded: str) -> bool:
    try:
        prefix, iterations_s, salt_s, digest_s = encoded.split("$")
        if prefix != _HASH_PREFIX:
            return False
        iterations = int(iterations_s)
        salt = _b64d(salt_s)
        expected = _b64d(digest_s)
    except (ValueError, TypeError):
        return False
    if iterations < 1 or not salt or not expected:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def verify_password_hash(password: str, encoded: str) -> bool:
    """Check a password against a stored ``pbkdf2_sha256$...`` hash."""
    return _verify_hash(password or "", encoded or "")


def verify_password(password: str, settings: Settings) -> bool:
    """Check a password against ``DASHBOARD_PASSWORD_HASH`` (preferred) or ``DASHBOARD_PASSWORD``."""
    password = password or ""
    if settings.dashboard_password_hash:
        return _verify_hash(password, settings.dashboard_password_hash)
    if settings.dashboard_password:
        return hmac.compare_digest(
            password.encode("utf-8"), settings.dashboard_password.encode("utf-8")
        )
    # No password configured: burn comparable time so timing doesn't reveal that.
    _verify_hash(password, _DUMMY_HASH)
    return False


def verify_credentials(username: str, password: str, settings: Settings) -> bool:
    """Constant-time-ish username + password check. Username ignores case and outer spaces."""
    if not settings.login_enabled:
        return False
    expected_user = settings.dashboard_username.strip().casefold().encode("utf-8")
    given_user = (username or "").strip().casefold().encode("utf-8")
    user_ok = hmac.compare_digest(given_user, expected_user)
    password_ok = verify_password(password or "", settings)
    return bool(user_ok and password_ok)


# -- Session tokens -----------------------------------------------------


@dataclass(frozen=True)
class SessionPrincipal:
    """The signed-in dashboard account carried by a session cookie."""

    user_id: int
    username: str


def is_admin_username(settings: Settings, username: str | None) -> bool:
    """True when ``username`` is the administrator account (``sachin``).

    The admin is the owner's dashboard account (``DASHBOARD_USERNAME``,
    default ``Sachin``). Only that signed-in account may create new accounts
    for other people; the username is reserved so nobody else can hold it.
    """
    name = (username or "").strip()
    if not name:
        return False
    admin = (settings.dashboard_username or "").strip() or "Sachin"
    return name.casefold() == admin.casefold()


def _session_secret(settings: Settings) -> bytes:
    if settings.dashboard_session_secret:
        return settings.dashboard_session_secret.encode("utf-8")
    material = "\0".join(
        [
            "saish-session-v1",
            settings.dashboard_username.strip().casefold(),
            settings.dashboard_password_hash or "",
            settings.dashboard_password or "",
        ]
    )
    return hashlib.sha256(material.encode("utf-8")).digest()


def _sign(settings: Settings, body: str) -> str:
    return hmac.new(_session_secret(settings), body.encode("ascii"), hashlib.sha256).hexdigest()


def make_session_token(
    settings: Settings,
    user_id: int,
    username: str,
    *,
    ttl_seconds: int | None = None,
    now: float | None = None,
) -> str:
    """Create ``<base64url payload>.<hex signature>`` for one dashboard user."""
    clean_user = (username or "").strip()
    if not clean_user or "|" in clean_user:
        raise ValueError("username must be a non-empty string without '|'")
    issued = int(now if now is not None else time.time())
    if ttl_seconds is None:
        ttl_seconds = int(settings.dashboard_session_days * 86_400)
    expires = issued + int(ttl_seconds)
    payload = f"v2|{int(user_id)}|{clean_user}|{issued}|{expires}".encode("utf-8")
    body = _b64e(payload)
    return f"{body}.{_sign(settings, body)}"


def verify_session_token(
    token: str | None, settings: Settings, *, now: float | None = None
) -> SessionPrincipal | None:
    """Return the signed-in account for a valid, unexpired token, else ``None``."""
    if not token or not settings.login_enabled or "." not in token:
        return None
    body, _, signature = token.rpartition(".")
    if not body or not signature:
        return None
    try:
        expected = _sign(settings, body)
    except UnicodeEncodeError:
        return None
    if not signature.isascii() or not hmac.compare_digest(signature.lower(), expected):
        return None
    try:
        payload = _b64d(body).decode("utf-8")
        version, user_s, username, issued_s, expires_s = payload.split("|")
        user_id, issued, expires = int(user_s), int(issued_s), int(expires_s)
    except (ValueError, TypeError):
        return None
    if version != "v2" or user_id < 1 or not username.strip() or "|" in username:
        return None
    current = time.time() if now is None else now
    if expires <= current or issued > current + 300:
        return None
    return SessionPrincipal(user_id=user_id, username=username)

# ── Cookies ────────────────────────────────────────────────────────────


def request_is_https(request: Any) -> bool:
    """True when the browser reached us over HTTPS directly or via a proxy (ngrok etc.)."""
    forwarded = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
    if forwarded:
        return forwarded == "https"
    return request.url.scheme == "https"


def set_session_cookie(response: Any, request: Any, settings: Settings, token: str) -> None:
    response.set_cookie(
        key=SESSION_COOKIE,
        value=token,
        max_age=int(settings.dashboard_session_days * 86_400),
        httponly=True,
        samesite="lax",
        secure=request_is_https(request),
        path="/",
    )


def clear_session_cookie(response: Any, request: Any) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=request_is_https(request),
    )


# ── Brute-force throttle ───────────────────────────────────────────────


class LoginThrottle:
    """In-memory sliding-window limiter per client key (failures only)."""

    def __init__(self, *, max_failures: int = 8, window_seconds: float = 600.0) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._fails: dict[str, deque[float]] = defaultdict(deque)

    def retry_after(self, key: str, now: float | None = None) -> int:
        """Seconds until another attempt is allowed, or 0 if not blocked."""
        q = self._fails.get(key)
        if not q:
            return 0
        now = time.time() if now is None else now
        cutoff = now - self.window_seconds
        while q and q[0] <= cutoff:
            q.popleft()
        if not q:
            self._fails.pop(key, None)
            return 0
        if len(q) < self.max_failures:
            return 0
        return max(1, int(q[0] + self.window_seconds - now) + 1)

    def record_failure(self, key: str, now: float | None = None) -> None:
        self._fails[key].append(time.time() if now is None else now)

    def reset(self, key: str) -> None:
        self._fails.pop(key, None)

    def clear(self) -> None:
        self._fails.clear()
