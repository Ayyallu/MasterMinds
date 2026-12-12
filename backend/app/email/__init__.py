"""Provider-independent account email (US-04).

``send_email`` returns True only when a real provider accepted the message.
With the default ``console`` provider nothing is sent, so callers fall back to
showing the one-time link once, exactly as before email existed.

Message bodies carry one-time links, so they are never logged.
"""
from app.email.service import (
    EmailMessage,
    email_enabled,
    get_email_provider,
    send_email,
    set_email_provider,
)

__all__ = [
    "EmailMessage",
    "email_enabled",
    "get_email_provider",
    "send_email",
    "set_email_provider",
]
