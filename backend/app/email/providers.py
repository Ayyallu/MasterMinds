"""Email providers: console (default, sends nothing), SMTP and Resend."""
from __future__ import annotations

import asyncio
import ipaddress
import smtplib
import socket
import ssl
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.headerregistry import Address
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

    def __init__(self, message: str, code: str = "other") -> None:
        super().__init__(message)
        self.code = code  # why, for the person who set the server up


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


#: Colleges' mail servers get threads of their own, so a slow one never holds
#: up signing in (argon2 uses the shared threads).
_COLLEGE_THREADS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="college-smtp")


def public_address(host: str, port: int) -> tuple:
    """The address to connect to. A college names the host, so it must never
    lead into our own network."""
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    for *_, address in found:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            raise EmailError("The mail server is not a public address", "address")
    # IPv4 first: many hosts have no way out over IPv6.
    return min(found, key=lambda f: f[0] != socket.AF_INET)[4]


class _Smtp(smtplib.SMTP):
    def _get_socket(self, host, port, timeout):
        # The checked address itself, so a second look-up cannot change it.
        return socket.create_connection(public_address(host, port)[:2], timeout)


class _SmtpSsl(smtplib.SMTP_SSL):
    def _get_socket(self, host, port, timeout):
        plain = socket.create_connection(public_address(host, port)[:2], timeout)
        return self.context.wrap_socket(plain, server_hostname=host)


class CollegeSmtpProvider(EmailProvider):
    """A college's own mail server (US-138): always encrypted, public addresses only."""

    name = "college-smtp"
    delivers = True

    def __init__(
        self, *, host: str, port: int, username: str, password: str, sender_name: str, sender_email: str,
        timeout: float,
    ) -> None:
        self.host, self.port, self.username, self.password = host, port, username, password
        self.sender_name, self.sender_email, self.timeout = sender_name, sender_email, timeout

    def mime(self, message: EmailMessage) -> MimeMessage:
        mime = MimeMessage()
        mime["From"] = Address(self.sender_name, addr_spec=self.sender_email)
        mime["To"] = message.to
        mime["Subject"] = message.subject
        mime.set_content(message.text)
        if message.html:
            mime.add_alternative(message.html, subtype="html")
        return mime

    def _send_sync(self, message: EmailMessage, opened: list) -> None:
        context = ssl.create_default_context()
        client = _SmtpSsl(timeout=self.timeout, context=context) if self.port == 465 else _Smtp(timeout=self.timeout)
        opened.append(client)
        try:
            code, _ = client.connect(self.host, self.port)
            if code != 220:
                raise EmailError("The mail server did not answer", "connect")
            if self.port != 465:
                client.starttls(context=context)
            try:
                client.login(self.username, self.password)
            except smtplib.SMTPServerDisconnected:  # some hang up on a wrong password
                raise EmailError("The mail server ended the sign-in", "login") from None
            client.send_message(self.mime(message))
        finally:
            client.close()

    async def send(self, message: EmailMessage) -> None:
        opened: list = []
        call = asyncio.get_running_loop().run_in_executor(_COLLEGE_THREADS, self._send_sync, message, opened)
        try:
            await asyncio.wait_for(call, timeout=self.timeout * 2)
        except EmailError:
            raise
        except Exception as exc:  # noqa: BLE001 - every failure is reported as its kind only
            if isinstance(exc, TimeoutError) and opened and opened[0].sock:
                try:  # frees the thread of a server that answers byte by byte
                    opened[0].sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            raise EmailError(f"College mail server: {type(exc).__name__}", _smtp_code(exc)) from None


def _smtp_code(exc: Exception) -> str:
    if isinstance(exc, (smtplib.SMTPAuthenticationError, UnicodeError)):
        return "login"
    if isinstance(exc, (ssl.SSLError, smtplib.SMTPNotSupportedError)):
        return "tls"
    if isinstance(exc, smtplib.SMTPSenderRefused):
        return "sender"
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        return "recipient"
    if isinstance(exc, (OSError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected)) and not (
        isinstance(exc, smtplib.SMTPResponseException)
    ):
        return "connect"
    return "other"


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
