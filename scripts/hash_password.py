"""Hash a dashboard password for ``DASHBOARD_PASSWORD_HASH`` in .env.

Usage (from the project root):

    python scripts/hash_password.py             # prompts for the password (hidden input)
    python scripts/hash_password.py --check "the password" "<hash from .env>"

Copy the printed ``pbkdf2_sha256$...`` value into .env:

    DASHBOARD_USERNAME=Sachin
    DASHBOARD_PASSWORD_HASH=pbkdf2_sha256$...
    DASHBOARD_SESSION_SECRET=<any long random string>

Restart the server afterwards. Existing sessions stay valid until the hash or
``DASHBOARD_SESSION_SECRET`` changes.
"""

from __future__ import annotations

import argparse
import getpass
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.auth import DEFAULT_ITERATIONS, hash_password  # noqa: E402


def verify_hash(password: str, encoded: str) -> bool:
    import hashlib
    import hmac

    from app.auth import _b64d  # local helper reuse

    try:
        prefix, iterations_s, salt_s, digest_s = encoded.split("$")
        if prefix != "pbkdf2_sha256":
            return False
        salt, expected = _b64d(salt_s), _b64d(digest_s)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iterations_s))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate, expected)


def main() -> int:
    parser = argparse.ArgumentParser(description="Create or check a SAISH dashboard password hash.")
    parser.add_argument("--iterations", type=int, default=DEFAULT_ITERATIONS, help="PBKDF2 iterations")
    parser.add_argument("--check", nargs=2, metavar=("PASSWORD", "HASH"), help="verify PASSWORD against HASH")
    args = parser.parse_args()

    if args.check:
        password, encoded = args.check
        ok = verify_hash(password, encoded)
        print("Password matches the hash." if ok else "Password does NOT match the hash.")
        return 0 if ok else 1

    password = getpass.getpass("New dashboard password: ")
    if not password:
        print("Password cannot be empty.", file=sys.stderr)
        return 2
    if len(password) < 8:
        print("Warning: shorter than 8 characters.", file=sys.stderr)
    confirm = getpass.getpass("Repeat password: ")
    if password != confirm:
        print("Passwords do not match.", file=sys.stderr)
        return 2

    print()
    print("Add this line to .env (and remove DASHBOARD_PASSWORD if set):")
    print(f"DASHBOARD_PASSWORD_HASH={hash_password(password, iterations=args.iterations)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
