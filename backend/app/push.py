"""Sends messages to phones through Firebase Cloud Messaging (US-104).

Off until ``FCM_SERVICE_ACCOUNT`` holds the JSON key of a Firebase service
account. Firebase also passes messages on to iPhones. The addresses are fixed;
neither the key nor the id of a phone is ever logged.
"""
from __future__ import annotations

import json
import logging
import time
from enum import Enum
from typing import Protocol

import httpx
import jwt

from app.config import get_settings

log = logging.getLogger("masterminds.push")

TOKEN_URL = "https://oauth2.googleapis.com/token"
SEND_URL = "https://fcm.googleapis.com/v1/projects/{project}/messages:send"
SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
FCM_ERROR = "type.googleapis.com/google.firebase.fcm.v1.FcmError"
KEEP_SECONDS = 24 * 3600  # for a phone that is switched off


class Outcome(Enum):
    sent = "sent"
    gone = "gone"  # the app was removed from the phone, or never was there
    retry = "retry"


class PushSender(Protocol):
    async def send(self, device_id: str, title: str, body: str, data: dict[str, str]) -> Outcome: ...


class FcmSender:
    def __init__(self, account: dict) -> None:
        self._project = account["project_id"]
        self._email = account["client_email"]
        self._key = account["private_key"]
        self._key_id = account.get("private_key_id")
        self._token = ""
        self._until = 0.0

    async def _access(self, client: httpx.AsyncClient) -> str:
        if time.monotonic() >= self._until:
            now = int(time.time())
            claim = jwt.encode(
                {"iss": self._email, "scope": SCOPE, "aud": TOKEN_URL, "iat": now, "exp": now + 3600},
                self._key, algorithm="RS256", headers={"kid": self._key_id} if self._key_id else None,
            )
            resp = await client.post(TOKEN_URL, data={
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": claim,
            })
            resp.raise_for_status()
            answer = resp.json()
            self._token = answer["access_token"]
            self._until = time.monotonic() + int(answer.get("expires_in", 3600)) - 300
        return self._token

    async def send(self, device_id: str, title: str, body: str, data: dict[str, str]) -> Outcome:
        tag = f"{data.get('kind')}-{data.get('exam')}"
        message = {
            "fid": device_id,
            "notification": {"title": title, "body": body},
            "data": data,
            "android": {
                "ttl": f"{KEEP_SECONDS}s", "priority": "high",
                "notification": {"channelId": "messages", "tag": tag},
            },
            "apns": {
                "headers": {"apns-collapse-id": tag, "apns-expiration": str(int(time.time()) + KEEP_SECONDS)},
                "payload": {"aps": {"sound": "default"}},
            },
        }
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                token = await self._access(client)
                resp = await client.post(
                    SEND_URL.format(project=self._project),
                    headers={"Authorization": f"Bearer {token}"}, json={"message": message},
                )
        except (httpx.HTTPError, KeyError, ValueError, jwt.PyJWTError) as exc:
            log.warning("push not sent: %s", type(exc).__name__)
            return Outcome.retry
        if resp.is_success:
            return Outcome.sent
        code = _error_code(resp)
        if resp.status_code == 401:
            self._until = 0.0
        if code in ("UNREGISTERED", "SENDER_ID_MISMATCH"):
            return Outcome.gone
        log.warning("push not sent: HTTP %s %s", resp.status_code, code or "")
        return Outcome.retry


def _error_code(resp: httpx.Response) -> str | None:
    try:
        details = resp.json()["error"]["details"]
        return next((d.get("errorCode") for d in details if d.get("@type") == FCM_ERROR), None)
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


_sender: PushSender | None = None
_ready = False


def set_push_sender(sender: PushSender | None, *, ready: bool = True) -> None:
    """For tests. ``ready=False`` reads the settings again."""
    global _sender, _ready
    _sender, _ready = sender, ready


def get_push_sender() -> PushSender | None:
    global _sender, _ready
    if not _ready:
        _ready = True
        raw = get_settings().fcm_service_account.strip()
        if raw:
            try:
                _sender = FcmSender(json.loads(raw))
            except (ValueError, KeyError, TypeError):
                log.warning("FCM_SERVICE_ACCOUNT is not a service account key; phone messages are off")
    return _sender
