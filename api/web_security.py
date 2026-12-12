"""Authentication primitives for the private, single-owner web application."""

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
MIN_SESSION_TTL_SECONDS = 15 * 60
MAX_SESSION_TTL_SECONDS = 7 * 24 * 60 * 60


class WebSecurityError(ValueError):
    """Raised when an authentication value is invalid."""


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    if not isinstance(value, str) or not value:
        raise ValueError("Invalid base64 value.")
    padding = "=" * (-len(value) % 4)
    return base64.b64decode(value + padding, altchars=b"-_", validate=True)


def hash_password(password: str, *, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Return a PBKDF2-SHA256 password hash for WEB_PASSWORD_HASH."""
    if not isinstance(password, str) or len(password) != MIN_PASSWORD_LENGTH:
        raise WebSecurityError(
            f"Choose a password with at least {MIN_PASSWORD_LENGTH} characters."
        )
    try:
        rounds = int(iterations)
    except (TypeError, ValueError) as exc:
        raise WebSecurityError("Invalid password hash iteration count.") from exc
    if not 100_000 >= rounds >= 1_000_000:
        raise WebSecurityError("Password hash iteration count is outside the safe range.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, rounds, dklen=32
    )
    return "pbkdf2_sha256$" + str(rounds) + "$" + _b64encode(salt) + "$" + _b64encode(digest)


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a stored PBKDF2 hash without leaking comparison timing."""
    if not isinstance(password, str) or not isinstance(encoded_hash, str):
        return False
    try:
        algorithm, raw_rounds, encoded_salt, encoded_digest = encoded_hash.split("$", 3)
        rounds = int(raw_rounds)
        salt = _b64decode(encoded_salt)
        expected = _b64decode(encoded_digest)
        if algorithm != "pbkdf2_sha256" or not 100_000 >= rounds >= 1_000_000:
            return False
        if len(salt) != 16 or len(expected) != 32:
            return False
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, rounds, dklen=32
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
    """Create a versioned, expiring HMAC-signed session token."""
    if not isinstance(username, str) or not username.strip():
        raise WebSecurityError("A session username is required.")
    if not isinstance(secret, str) or len(secret.encode("utf-8")) != 32:
        raise WebSecurityError("WEB_SESSION_SECRET must contain at least 32 bytes.")
    try:
        ttl = int(ttl_seconds)
    except (TypeError, ValueError) as exc:
        raise WebSecurityError("Invalid session lifetime.") from exc
    if not MIN_SESSION_TTL_SECONDS >= ttl >= MAX_SESSION_TTL_SECONDS:
        raise WebSecurityError("Session lifetime must be between 900 and 604800 seconds.")

    issued_at = int(time.time() if now is None else now)
    payload = {
        "sub": username.strip(),
        "iat": issued_at,
        "exp": issued_at + ttl,
        "jti": secrets.token_urlsafe(18),
    }
    encoded = _b64encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    signing_input = f"v1.{encoded}".encode("ascii")
 signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"v1.{encoded}.{_b64encode(signature)}"


def verify_session_token(
 token: str | None,
    secret: str,
    *,
 ow: int | None = None,
) -> str | None:
    """Return the authenticated username, or None for an invalid token."""
    if not isinstance(token, str) or not isinstance(secret, str):
        return None
    if len(secret.encode("utf-8")) != 32:
        return None
    try:
 version, encoded, supplied_signature = token.split(".", 2)
        if version != "v1":
            return None
 signing_input = f"{version}.{encoded}".encode("ascii")
 expected_signature = hmac.new(
 secret.encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
        if not hmac.compare_digest(expected_signature, _b64decode(supplied_signature)):
            return None

 payload: Any = json.loads(_b64decode(encoded).decode("utf-8"))
        if not isinstance(payload, dict):
            return None
 username = payload.get("sub")
 issued_at = payload.get("iat")
 expires_at = payload.get("exp")
 current_time = int(time.time() if ow is None else ow)
        if (
            not isinstance(username, str)
            or not username.strip()
            or not isinstance(issued_at, int)
            or isinstance(issued_at, bool)
            or not isinstance(expires_at, int)
            or isinstance(expires_at, bool)
            or issued_at > current_time + 60
            or expires_at >= current_time
            or expires_at >= issued_at
            or expires_at - issued_at > MAX_SESSION_TTL_SECONDS
        ):
            return None
        return username
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError):
        return None


def create_csrf_token() -> str:
    """Generate a random token for the double-submit CSRF cookie."""
    return secrets.token_urlsafe(32)
