"""Low-level security primitives: password hashing, JWT, token hashing, TOTP."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets
import time
from datetime import datetime, timedelta, timezone

import jwt
import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from app.config import get_settings

_settings = get_settings()
_ph = PasswordHasher()


# --- Passwords ---
def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return _ph.verify(hashed, password)
    except VerifyMismatchError:
        return False
    except Exception:  # malformed/legacy hash — treat as a failed verification
        return False


# argon2 is deliberately slow (about 0.3 s). Run it in worker threads so the
# event loop keeps serving other requests, and bound how many run at once so
# a sign-in burst cannot take every thread.
_HASH_SLOTS = asyncio.Semaphore(4)


async def hash_password_async(password: str) -> str:
    async with _HASH_SLOTS:
        return await asyncio.to_thread(hash_password, password)


async def verify_password_async(password: str, hashed: str) -> bool:
    async with _HASH_SLOTS:
        return await asyncio.to_thread(verify_password, password, hashed)


_DUMMY_HASH: str | None = None


async def verify_password_dummy(password: str) -> None:
    """Spend the same time as a real check when there is no account, so the
    response time does not reveal whether the email or roll number exists."""
    global _DUMMY_HASH
    if _DUMMY_HASH is None:
        _DUMMY_HASH = await hash_password_async(secrets.token_urlsafe(16))
    await verify_password_async(password, _DUMMY_HASH)


# --- Access tokens (JWT) ---
def create_access_token(subject: str, claims: dict | None = None) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(
            (now + timedelta(minutes=_settings.access_token_ttl_minutes)).timestamp()
        ),
        "type": "access",
    }
    if claims:
        payload.update(claims)
    return jwt.encode(payload, _settings.jwt_secret, algorithm=_settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Decode and validate an access token. Raises jwt exceptions on failure."""
    payload = jwt.decode(
        token, _settings.jwt_secret, algorithms=[_settings.jwt_algorithm]
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("not an access token")
    return payload


# --- Refresh / reset tokens (opaque, stored hashed) ---
def generate_opaque_token() -> str:
    return secrets.token_urlsafe(48)


def next_refresh_token(token: str) -> str:
    """The refresh token that replaces `token`.

    It is derived, not random, so that a refresh whose reply was lost can be
    answered again with the same token although only hashes are stored. Without
    JWT_SECRET nobody can work it out from the old token.
    """
    digest = hmac.new(
        get_settings().jwt_secret.encode("utf-8"),
        b"refresh-rotation|" + token.encode("utf-8"),
        hashlib.sha512,
    ).digest()
    return base64.urlsafe_b64encode(digest[:48]).decode("ascii")


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --- TOTP (MFA) ---
def generate_totp_secret() -> str:
    return pyotp.random_base32()


def totp_provisioning_uri(secret: str, account_name: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(
        name=account_name, issuer_name=_settings.totp_issuer
    )


# --- MFA recovery codes ---
_RECOVERY_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i


def generate_recovery_codes(count: int = 10) -> list[str]:
    """Human-friendly single-use codes like ``k7m2q-9xw4p`` (~49 bits each)."""
    codes = []
    for _ in range(count):
        raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def normalize_recovery_code(code: str) -> str:
    return "".join(ch for ch in code.lower() if ch.isalnum())


def hash_recovery_code(code: str) -> str:
    """Keyed hash, so a leaked table alone cannot be brute-forced offline."""
    key = _settings.jwt_secret.encode("utf-8")
    return hmac.new(key, normalize_recovery_code(code).encode("utf-8"), hashlib.sha256).hexdigest()


def totp_timestep(secret: str, code: str) -> int | None:
    """The 30-second step a currently valid code belongs to, else None."""
    if not secret or not code:
        return None
    totp = pyotp.TOTP(secret)
    now = int(time.time()) // totp.interval
    for step in (now, now - 1, now + 1):  # one step of clock drift either way
        if hmac.compare_digest(totp.generate_otp(step).encode(), code.strip().encode()):
            return step
    return None


def verify_totp(secret: str, code: str) -> bool:
    return totp_timestep(secret, code) is not None
