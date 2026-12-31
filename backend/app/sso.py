"""Signing in with a Google or Microsoft account (US-53): OpenID Connect,
authorization code flow with PKCE.

The addresses are fixed and come from the companies' discovery documents
(accounts.google.com and login.microsoftonline.com/organizations/v2.0,
``/.well-known/openid-configuration``). What was typed or configured in a
college never becomes part of an address that the server calls.

What a company says about a person is taken only from its signed ID token, and
the email address only when the company vouches for its domain:
- Google: ``hd`` names the Workspace organisation, and ``email_verified``.
- Microsoft: any organisation can write any address into ``email``, so it is
  not read. ``preferred_username`` is a name in the directory ``tid``; the
  college names its own directory in its settings, and only that one counts.
"""
from __future__ import annotations

import base64
import hashlib
import logging
import re
import secrets
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx
import jwt

from app.config import get_settings

logger = logging.getLogger("masterminds.sso")

TIMEOUT = 10.0
KEYS_SECONDS = 3600
_GUID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")


class SsoError(Exception):
    """Signing in did not work; the text is only for the log."""


@dataclass(frozen=True)
class Provider:
    name: str
    authorize_url: str
    token_url: str
    keys_url: str
    scope: str


PROVIDERS = {
    "google": Provider(
        name="Google",
        authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
        token_url="https://oauth2.googleapis.com/token",
        keys_url="https://www.googleapis.com/oauth2/v3/certs",
        scope="openid email",
    ),
    "microsoft": Provider(
        name="Microsoft",
        authorize_url="https://login.microsoftonline.com/organizations/oauth2/v2.0/authorize",
        token_url="https://login.microsoftonline.com/organizations/oauth2/v2.0/token",
        keys_url="https://login.microsoftonline.com/organizations/discovery/v2.0/keys",
        scope="openid profile",
    ),
}


@dataclass(frozen=True)
class Identity:
    provider: str
    subject: str  # never changes, unlike the address
    email: str
    # Whose directory it is: the Workspace domain, or Microsoft's tenant id.
    organisation: str


def credentials(provider: str) -> tuple[str, str] | None:
    s = get_settings()
    pair = {
        "google": (s.google_client_id, s.google_client_secret),
        "microsoft": (s.microsoft_client_id, s.microsoft_client_secret),
    }[provider]
    return pair if all(pair) else None


def configured() -> list[str]:
    return [p for p in PROVIDERS if credentials(p)]


def redirect_uri() -> str:
    """Must be registered with both companies exactly like this."""
    return f"{get_settings().app_public_url.rstrip('/')}/login/sso"


def begin(provider: str) -> tuple[str, dict]:
    """The company's sign-in page, and what is needed to check its answer."""
    p, pair = PROVIDERS[provider], credentials(provider)
    if pair is None:
        raise SsoError(f"{provider} is not set up")
    secret = {k: secrets.token_urlsafe(32) for k in ("state", "nonce", "verifier")}
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(secret["verifier"].encode()).digest()).rstrip(b"=").decode()
    return f"{p.authorize_url}?" + urlencode({
        "client_id": pair[0], "response_type": "code", "scope": p.scope,
        "redirect_uri": redirect_uri(), "state": secret["state"], "nonce": secret["nonce"],
        "code_challenge": challenge, "code_challenge_method": "S256",
        # People at shared computers must be able to choose who they are.
        "prompt": "select_account",
    }), secret


def _client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT)


_keys: dict[str, tuple[float, dict[str, jwt.PyJWK]]] = {}


async def _key(client: httpx.AsyncClient, url: str, kid: str) -> jwt.PyJWK:
    at, keys = _keys.get(url, (0.0, {}))
    age = time.monotonic() - at
    # An unknown key is a new one, but asking again is limited.
    if not keys or age > KEYS_SECONDS or (kid not in keys and age > 60):
        resp = await client.get(url)
        resp.raise_for_status()
        keys = {k.key_id: k for k in jwt.PyJWKSet.from_dict(resp.json()).keys if k.key_id}
        _keys[url] = (time.monotonic(), keys)
    if kid not in keys:
        raise SsoError("unknown signing key")
    return keys[kid]


async def finish(provider: str, code: str, *, nonce: str, verifier: str) -> Identity:
    """Exchange the code for the ID token and read who it is."""
    p, pair = PROVIDERS[provider], credentials(provider)
    if pair is None:
        raise SsoError(f"{provider} is not set up")
    try:
        async with _client() as client:
            resp = await client.post(p.token_url, data={
                "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(),
                "client_id": pair[0], "client_secret": pair[1], "code_verifier": verifier,
            })
            if resp.status_code != 200:
                raise SsoError(f"token request refused ({resp.status_code})")
            token = resp.json()["id_token"]
            key = await _key(client, p.keys_url, jwt.get_unverified_header(token)["kid"])
        claims = jwt.decode(
            token, key.key, algorithms=["RS256"], audience=pair[0], leeway=60,
            options={"require": ["exp", "iat", "iss", "sub", "aud"]},
        )
        if not secrets.compare_digest(str(claims.get("nonce") or ""), nonce):
            raise SsoError("nonce does not match")
        return _google(claims) if provider == "google" else _microsoft(claims)
    except SsoError:
        raise
    except (httpx.HTTPError, jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        # The kind only: messages can hold parts of the token.
        raise SsoError(type(exc).__name__) from None


def _google(claims: dict) -> Identity:
    if claims["iss"] not in ("https://accounts.google.com", "accounts.google.com"):
        raise SsoError("wrong issuer")
    if claims.get("email_verified") is not True:
        raise SsoError("email not verified")
    # No ``hd``: a private Google account, which belongs to no college.
    return Identity("google", claims["sub"], str(claims["email"]).lower(), str(claims.get("hd") or "").lower())


def _microsoft(claims: dict) -> Identity:
    tenant = str(claims["tid"]).lower()
    if not _GUID.fullmatch(tenant) or claims["iss"] != f"https://login.microsoftonline.com/{tenant}/v2.0":
        raise SsoError("wrong issuer")
    # Members have a user name under a domain that Microsoft has checked for this
    # directory. A guest can come with any address, and names the directory
    # that signed them in.
    if tenant not in str(claims.get("idp") or tenant).lower():
        raise SsoError("guest of the directory")
    # ``oid`` is the person in that directory, the same for every app.
    return Identity("microsoft", f"{tenant}:{claims.get('oid') or claims['sub']}",
                    str(claims["preferred_username"]).lower(), tenant)
