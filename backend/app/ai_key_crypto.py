"""Encryption for AI provider keys saved in the portal (US-59).

AES-256-GCM with a key derived from AI_KEYS_SECRET. The owner (platform or
college) and provider are bound to the ciphertext, so a stored value copied to
another college's row cannot be decrypted there.
"""
from __future__ import annotations

import base64
import binascii
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings

MIN_SECRET_LEN = 32
_VERSION = "v1:"


class KeyStoreError(Exception):
    """The secret is missing, or a saved key cannot be decrypted with it."""


def ready() -> bool:
    return len(get_settings().ai_keys_secret.strip()) >= MIN_SECRET_LEN


def _cipher() -> AESGCM:
    if not ready():
        raise KeyStoreError("AI_KEYS_SECRET is not set")
    secret = get_settings().ai_keys_secret.strip().encode()
    return AESGCM(HKDF(hashes.SHA256(), 32, salt=None, info=b"masterminds-ai-keys-v1").derive(secret))


def _context(institution_id: int | None, provider: str) -> bytes:
    return f"{'platform' if institution_id is None else institution_id}:{provider}".encode()


def encrypt(value: str, institution_id: int | None, provider: str) -> str:
    nonce = os.urandom(12)
    sealed = _cipher().encrypt(nonce, value.encode(), _context(institution_id, provider))
    return _VERSION + base64.b64encode(nonce + sealed).decode()


def decrypt(stored: str, institution_id: int | None, provider: str) -> str:
    cipher = _cipher()
    try:
        raw = base64.b64decode(stored.removeprefix(_VERSION), validate=True)
        return cipher.decrypt(raw[:12], raw[12:], _context(institution_id, provider)).decode()
    except (InvalidTag, ValueError, binascii.Error) as exc:
        raise KeyStoreError("The saved key cannot be decrypted") from exc
