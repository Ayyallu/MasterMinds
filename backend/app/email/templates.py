"""Plain-text + minimal HTML bodies for account emails."""
from __future__ import annotations

from html import escape
from urllib.parse import quote

from app.config import get_settings
from app.email.providers import EmailMessage

PRODUCT = "MasterMinds"


def app_link(path: str, token: str) -> str:
    base = get_settings().app_public_url.rstrip("/")
    return f"{base}{path}?token={quote(token, safe='')}"


def _render(to: str, subject: str, intro: list[str], link: str, button: str, outro: list[str]) -> EmailMessage:
    text = "\n\n".join([*intro, f"{button}: {link}", *outro, f"— {PRODUCT}"])
    paras = "".join(f"<p>{escape(p)}</p>" for p in intro)
    tail = "".join(f"<p style=\"color:#555\">{escape(p)}</p>" for p in outro)
    html = (
        "<div style=\"font-family:system-ui,sans-serif;max-width:560px;line-height:1.5\">"
        f"{paras}"
        f"<p><a href=\"{escape(link, quote=True)}\" style=\"display:inline-block;padding:10px 18px;"
        "background:#2f5bea;color:#fff;border-radius:6px;text-decoration:none\">"
        f"{escape(button)}</a></p>"
        f"<p style=\"color:#555;font-size:13px\">Or paste this link into your browser:<br>{escape(link)}</p>"
        f"{tail}<p style=\"color:#888\">— {PRODUCT}</p></div>"
    )
    return EmailMessage(to=to, subject=subject, text=text, html=html)


_IGNORE = "If you weren't expecting this email you can ignore it."


def invitation(to: str, token: str, institution_name: str, role: str) -> EmailMessage:
    who = "a teacher" if role == "teacher" else "a student"
    return _render(
        to,
        f"You're invited to join {institution_name} on {PRODUCT}",
        [f"{institution_name} has invited you to join {PRODUCT} as {who}.",
         "Open the link to set your name and password. It works once and expires in 14 days."],
        app_link("/invite", token),
        "Accept invitation",
        [_IGNORE],
    )


def password_reset(to: str, token: str, ttl_minutes: int) -> EmailMessage:
    return _render(
        to,
        f"Reset your {PRODUCT} password",
        ["Someone (hopefully you) asked to reset your password.",
         f"The link works once and expires in {ttl_minutes} minutes."],
        app_link("/reset-password", token),
        "Choose a new password",
        ["If you didn't ask for this, ignore this email — your password stays the same."],
    )


def access_link(to: str, token: str, institution_name: str) -> EmailMessage:
    return _render(
        to,
        f"Set your {PRODUCT} password",
        [f"An administrator at {institution_name} sent you a link to set your password.",
         "It works once and expires in 7 days."],
        app_link("/reset-password", token),
        "Set my password",
        [_IGNORE],
    )


def platform_access_link(to: str, token: str, institution_name: str | None) -> EmailMessage:
    """US-46: sent when the Super Admin helps with an account."""
    where = f" for your {institution_name} account" if institution_name else ""
    return _render(
        to,
        f"Set your {PRODUCT} password",
        [f"{PRODUCT} support sent you a link to set your password{where}.",
         "It works once and expires in 7 days."],
        app_link("/reset-password", token),
        "Set my password",
        [_IGNORE],
    )


def first_admin_welcome(to: str, token: str, institution_name: str) -> EmailMessage:
    return _render(
        to,
        f"Your {PRODUCT} administrator account for {institution_name}",
        [f"You are the Institution Admin for {institution_name} on {PRODUCT}.",
         "Open the link to choose your password, then sign in with this email address. "
         "The link works once and expires in 7 days."],
        app_link("/reset-password", token),
        "Choose my password",
        [_IGNORE],
    )


def account_created(to: str, token: str, institution_name: str) -> EmailMessage:
    return _render(
        to,
        f"Your {PRODUCT} account at {institution_name}",
        [f"An account was created for you at {institution_name} on {PRODUCT}.",
         "Open the link to choose your password. It works once and expires in 7 days."],
        app_link("/reset-password", token),
        "Choose my password",
        [_IGNORE],
    )


def ai_budget_warning(to: str, institution_name: str, spent: str, budget: str, month: str) -> EmailMessage:
    """US-38: sent once per month when a college reaches 80% of its AI budget."""
    link = get_settings().app_public_url.rstrip("/") + "/admin/ai"
    return _render(
        to,
        f"{institution_name} has used 80% of this month's AI budget",
        [f"{institution_name} has spent ₹{spent} of its ₹{budget} AI budget for {month}.",
         "When the budget is used up, AI question generation stops until next month or until "
         "the Super Admin adds a top-up. Ask the Super Admin now if more is needed."],
        link,
        "Open AI questions",
        ["You get this email once a month per college."],
    )
