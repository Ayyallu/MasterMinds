from __future__ import annotations

import logging

from app.config import get_settings
from app.email.providers import (
    ConsoleProvider,
    EmailError,
    EmailMessage,
    EmailProvider,
    ResendProvider,
    SmtpProvider,
)

log = logging.getLogger("app.email")

_override: EmailProvider | None = None
_cached: EmailProvider | None = None


def set_email_provider(provider: EmailProvider | None) -> None:
    """Tests (or a future admin switch) can replace the provider."""
    global _override
    _override = provider


def _build() -> EmailProvider:
    s = get_settings()
    choice = s.email_provider.strip().lower()
    timeout = s.email_timeout_seconds
    if choice == "smtp":
        if s.smtp_host and s.email_from:
            return SmtpProvider(
                host=s.smtp_host,
                port=s.smtp_port,
                username=s.smtp_username,
                password=s.smtp_password,
                sender=s.email_from,
                starttls=s.smtp_starttls,
                use_ssl=s.smtp_ssl,
                timeout=timeout,
            )
        log.warning("EMAIL_PROVIDER=smtp but SMTP_HOST or EMAIL_FROM is missing; email disabled")
    elif choice == "resend":
        if s.resend_api_key and s.email_from:
            return ResendProvider(api_key=s.resend_api_key, sender=s.email_from, timeout=timeout)
        log.warning("EMAIL_PROVIDER=resend but RESEND_API_KEY or EMAIL_FROM is missing; email disabled")
    elif choice not in ("", "console"):
        log.warning("Unknown EMAIL_PROVIDER %r; email disabled", choice)
    return ConsoleProvider()


def get_email_provider() -> EmailProvider:
    global _cached
    if _override is not None:
        return _override
    if _cached is None:
        _cached = _build()
    return _cached


def email_enabled() -> bool:
    return get_email_provider().delivers


async def send_email(message: EmailMessage, *, kind: str, provider: EmailProvider | None = None) -> bool:
    """Try to deliver; never raises. Logs the kind only — never the body.
    ``provider``: the college's own mail server (``college_email_service``);
    without it the server's."""
    provider = provider or get_email_provider()
    if not provider.delivers:
        return False
    try:
        await provider.send(message)
    except EmailError as exc:
        log.warning("email.%s not delivered via %s: %s", kind, provider.name, exc)
        return False
    except Exception:  # noqa: BLE001 - a mail outage must never fail the request
        log.exception("email.%s crashed in provider %s", kind, provider.name)
        return False
    log.info("email.%s delivered via %s", kind, provider.name)
    return True
