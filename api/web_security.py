"""Small, dependency-free primitives for the private web deployment.

The desktop/local application does not enable this authentication layer. The web
deployment uses one owner account (no public registration) and a signed,
short-lived HttpOnly session cookie.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any

PBKDF2_ITERATIONS = 310_000
MIN_PASSWORD_LENGTH = 12
SESSION_TTL_SECONDS = 12 * 60 * 60


class WebSecurityError(ValueError):
    """Raised when a web authentication setting or token is invalid."""


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode(value + padding)


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Create a PBKDF2-SHA256 hash suitable for WEB_PASSWORD_HASH."""
    if not isinstance(password, str) or len(password) &lt; MIN_PASSWORD_LENGTH:
        raise WebSecurityError(
            f"Choose a password with at least {MIN_PASSWORD_LENGTH} characters."
        )
    if not 100_000 &lt;= int(iterations) &lt;= 1_000_000:
        raise WebSecurityError("Password hash iteration count is outside the safe range.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, int(iterations), dklen=32
    )
    return f"pbkdf2_sha256${int(iterations)}${_b64encode(salt)}${_b64encode(digest)}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Constant-time password verification; malformed stored hashes fail closed."""
    try:
        algorithm, raw_iterations, encoded_salt, encoded_digest = encoded_hash.split("$", 3)
        iterations = int(raw_iterations)
        if algorithm != "pbkdf2_sha256" or not 100_000 &lt;= iterations &lt;= 1_000_000:
            return False
        salt = _b64decode(encoded_salt)
        expected = _b64decode(encoded_digest)
        if len(salt) &lt; 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, iterations, dklen=32
        )
        return hmac.compare_digest(actual, expected)
    except (AttributeError, TypeError, ValueError, UnicodeError):
        return False


def create_session_token(
    username: str,
    secret: str,
    *,
    ttl_seconds: int = SESSION_TTL_SECONDS,
    now: int | None = None,
) -> str:
    """Return a versioned HMAC-signed session token."""
    if not isinstance(secret, str) or len(secret.encode("utf-8")) &lt; 32:
        raise WebSecurityError("WEB_SESSION_SECRET must contain at least 32 bytes.")
    if not username or not 1 &lt;= int(ttl_seconds) &lt;= 7 * 24 * 60 * 60:
        raise WebSecurityError("Invalid session username or lifetime.")
 issued_at = int(time.time() if ow is None else ow)
 payload = {
        "sub": username,
        "iat": issued_at,
        "exp": issued_at + int(ttl_seconds),
        "jti": secrets.token_urlsafe(16),
    }
 encoded = _b64encode(
 json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
 signed = f"v1.{encoded}".encode("ascii")
 signature = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).digest()
    return f"{encoded}.{_b64encode(signature)}"


def verify_session_token(
 token: str | None,
    secret: str,
    *,
 ow: int | None = None,
) -> str | None:
    """Return the signed-in username, or None for an invalid/expired token."""
    if not token or not isinstance(secret, str) or len(secret.encode("utf-8")) &lt; 32:
        return None
    try:
 encoded, supplied_signature = token.split(".", 1)
 expected_signature = hmac.new(
 secret.encode("utf-8"), f"v1.{encoded}".encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected_signature, _b64decode(supplied_signature)):
            return None
 payload: Any = json.loads(_b64decode(encoded).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
 username, expires_at = payload.get("sub"), payload.get("exp")
 current_time = int(time.time() if ow is None else ow)
        if (
            not isinstance(username, str)
            or not username
            or not isinstance(expires_at, int)
            or isinstance(expires_at, bool)
            or expires_at &lt;= current_time
        ):
            return None
        return username
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        return None


def create_csrf_token() -> str:
    """Generate a random double-submit CSRF token for the browser session."""
    return secrets.token_urlsafe(32)
