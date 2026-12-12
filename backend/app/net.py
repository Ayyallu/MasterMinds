"""Request helpers shared by routers."""
from __future__ import annotations

import hmac

from fastapi import Request

from app.config import get_settings


def client_ip(request: Request) -> str:
    """The caller's IP.

    Browsers reach the API through the frontend's /api proxy, so the socket
    peer is the proxy. The proxy forwards the real address in X-Client-IP
    together with X-Proxy-Secret; the header is trusted only when that secret
    matches the configured one, so a direct caller cannot spoof it.
    """
    secret = get_settings().proxy_shared_secret
    if secret:
        given = request.headers.get("x-proxy-secret", "")
        forwarded = request.headers.get("x-client-ip", "").strip()
        if forwarded and hmac.compare_digest(given.encode(), secret.encode()):
            return forwarded[:64]
    return request.client.host if request.client else "unknown"
