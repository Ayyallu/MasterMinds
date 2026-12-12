"""Email providers: console (default, sends nothing), SMTP and Resend."""
from __future__ import annotations

import asyncio
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage as MimeMessage

import httpx


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    text: str
    html: str | None = None


class EmailError(Exception):
    """Delivery failed. The message never includes the email body."""


class EmailProvider:
    name = "base"
    #: False means "nothing is delivered" -> callers show the link instead.
    delivers = False

    async def send(self, message: EmailMessage) -> None:  # pragma: no cover
        raise NotImplementedError


class ConsoleProvider(EmailProvider):
    """Default. Delivers nothing; the UI keeps showing links once."""

    name = "console"
    delivers = False

    async def send(self, message: EmailMessage) -> None:
        raise EmailError("Email delivery is not configured")


class SmtpProvider(EmailProvider):
    """Any SMTP relay (Brevo, SES, Mailgun, Gmail…). Standard library only."""

    name = "smtp"
    delivers = True

    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
        starttls: bool,
        use_ssl: bool,
        timeout: float,
    ) -> None:
        self.host, self.port = host, port
        self.username, self.password = username, password
        self.sender, self.starttls, self.use_ssl = sender, starttls, use_ssl
        self.timeout = timeout

    def _mime(self, message: EmailMessage) -> MimeMessage:
        mime = MimeMessage()
        mime["From"] = self.sender
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text)
        if message.html:
            mime.add_alternative(message.html, subtype="html")
        return mime

    def _send_sync(self, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        if self.use_ssl:
            client: smtplib.SMTP = smtplib.SMTP_SSL(
                self.host, self.port, timeout=self.timeout, context=context
            )
        else:
            client = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
        with client:
            if self.starttls and not self.use_ssl:
                client.starttls(context=context)
            if self.username:
                client.login(self.username, self.password)
            client.send_message(self._mime(message))

    async def send(self, message: EmailMessage) -> None:
        try:
            await asyncio.wait_for(
                asyncio.to_thread(self._send_sync, message), timeout=self.timeout + 2
            )
        except (OSError, smtplib.SMTPException, asyncio.TimeoutError) as exc:
            raise EmailError(f"SMTP delivery failed: {type(exc).__name__}") from None


class ResendProvider(EmailProvider):
    """Resend HTTPS API — for hosts that block outbound SMTP ports."""

    name = "resend"
    delivers = True
    url = "https://api.resend.com/emails"

    def __init__(self, *, api_key: str, sender: str, timeout: float) -> None:
        self.api_key, self.sender, self.timeout = api_key, sender, timeout

    async def send(self, message: EmailMessage) -> None:
        body: dict = {
            "from": self.sender,
            "to": [message.to],
            "subject": message.subject,
            "text": message.text,
        }
        if message.html:
            body["html"] = message.html
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                res = await client.post(
                    self.url,
                    json=body,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                )
        except httpx.HTTPError as exc:
            raise EmailError(f"Resend request failed: {type(exc).__name__}") from None
        if res.status_code >= 300:
            raise EmailError(f"Resend rejected the message (HTTP {res.status_code})")


class CapturingProvider(EmailProvider):
    """Test double: records messages instead of sending them."""

    name = "capture"
    delivers = True

    def __init__(self, fail: bool = False) -> None:
        self.sent: list[EmailMessage] = []
        self.fail = fail

    async def send(self, message: EmailMessage) -> None:
        if self.fail:
            raise EmailError("simulated failure")
        self.sent.append(message)
