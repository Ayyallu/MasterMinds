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
         "Open the link to set your name and password. It works once and expires in 14 days.",
         f"If you already have a {PRODUCT} account with this email, sign in on that page to join with it."],
        app_link("/invite", token),
        "Accept invitation",
        [_IGNORE],
    )


def mail_server_test(to: str, institution_name: str) -> EmailMessage:
    return _render(
        to,
        f"{PRODUCT} can send email for {institution_name}",
        [f"This is a test. {PRODUCT} now sends the emails of {institution_name} through your mail server."],
        f"{_base()}/admin/email",
        "Open the email settings",
        [],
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


def password_reset_bulk(to: str, token: str, college: str) -> EmailMessage:
    """US-58: the passwords of a whole college were reset."""
    return _render(
        to,
        f"Choose a new {PRODUCT} password",
        [f"The passwords of {college} were reset for safety. Your old password no longer works.",
         "Choose a new one with the button below. The link works once and expires in 7 days."],
        app_link("/reset-password", token),
        "Choose my password",
        ["If the link has expired, use \"Forgot password\" on the sign-in page."],
    )


def password_reset_by_admin(to: str, college: str | None) -> EmailMessage:
    """US-57: tells the owner that an administrator set a new password. The
    password itself is never emailed."""
    where = f" for your {college} account" if college else ""
    return _render(
        to,
        f"Your {PRODUCT} password was reset",
        [f"An administrator set a new password{where}. Your old password no longer works.",
         "Ask them for the new password. You will choose your own when you sign in."],
        f"{get_settings().app_public_url.rstrip('/')}/login",
        "Sign in",
        ["If you did not expect this, contact your college."],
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


# --- Notices (gap #1, 2026-12-22): exams, results, reviews, registrations ---
# Links send people to sign in first; a student link names the college so the
# roll-number sign-in form opens on it.

def _base() -> str:
    return get_settings().app_public_url.rstrip("/")


def _student_link(college_code: str | None) -> str:
    query = f"?college={quote(college_code, safe='')}&next=%2Fstudent" if college_code else "?next=%2Fstudent"
    return f"{_base()}/login{query}"


def _notice_outro(institution_name: str) -> list[str]:
    return [f"You get this email because you have an account at {institution_name} on {PRODUCT}."]


def exam_scheduled(
    to: str, *, institution_name: str, college_code: str | None, exam_title: str,
    course: str | None, opens: str, closes: str, duration_minutes: int, late_entry_minutes: int,
) -> EmailMessage:
    what = f"{exam_title} ({course})" if course else exam_title
    lines = [f"{what} is scheduled at {institution_name}.",
             f"It opens {opens} and closes {closes}. You have {duration_minutes} minutes once you start."]
    if late_entry_minutes:
        lines.append(f"You can start up to {late_entry_minutes} minutes after it opens.")
    return _render(to, f"Exam scheduled: {exam_title}", lines, _student_link(college_code),
                   "Open my exams", _notice_outro(institution_name))


def results_published(
    to: str, *, institution_name: str, college_code: str | None, exam_title: str, course: str | None,
) -> EmailMessage:
    what = f"{exam_title} ({course})" if course else exam_title
    return _render(to, f"Results released: {exam_title}",
                   [f"Your result for {what} is now available.",
                    "Sign in to see your score and your answers."],
                   _student_link(college_code), "See my result", _notice_outro(institution_name))


def certificate_withdrawn(
    to: str, *, institution_name: str, college_code: str | None, skill: str, reason: str,
) -> EmailMessage:
    return _render(to, f"Your certificate was withdrawn: {skill}",
                   [f"{institution_name} withdrew your certificate for {skill}. It is not valid any more.",
                    f"Reason: {reason}", "If you think this is a mistake, contact your college."],
                   _student_link(college_code), "Sign in", _notice_outro(institution_name))


def exam_decision(
    to: str, *, institution_name: str, exam_title: str, exam_id: int, approved: bool, reason: str | None = None,
) -> EmailMessage:
    if approved:
        subject = f"Exam approved: {exam_title}"
        lines = [f"Your exam {exam_title} was approved and its questions are now fixed.",
                 "A College Admin will schedule it."]
    else:
        subject = f"Exam sent back: {exam_title}"
        lines = [f"Your exam {exam_title} was sent back to draft."]
        if reason:
            lines.append(f"Reason: {reason}")
        lines.append("Make the changes and submit it for approval again.")
    return _render(to, subject, lines, f"{_base()}/admin/exams/{exam_id}", "Open the exam",
                   _notice_outro(institution_name))


def questions_reviewed(
    to: str, *, institution_name: str, approved: int, rejected: int, reasons: list[tuple[str, str]] | None = None,
) -> EmailMessage:
    """One email for every review of a person's questions in the last few minutes."""
    parts = []
    if approved:
        parts.append(f"{approved} approved")
    if rejected:
        parts.append(f"{rejected} sent back")
    lines = [f"Your questions were reviewed at {institution_name}: {' and '.join(parts)}."]
    for excerpt, why in (reasons or [])[:10]:
        lines.append(f"Sent back: \"{excerpt}\". Reason: {why}")
    if reasons and len(reasons) > 10:
        lines.append(f"... and {len(reasons) - 10} more in the question bank.")
    if rejected:
        lines.append("Questions that were sent back can be edited and submitted for review again.")
    return _render(to, "Your questions were reviewed", lines, f"{_base()}/admin/questions",
                   "Open the question bank", _notice_outro(institution_name))


SUGGESTION_STATUS = {
    "planned": "is planned", "done": "is done", "not_planned": "is not planned",
}


def suggestion_answered(
    to: str, *, institution_name: str, title: str, status: str, answer: str | None,
) -> EmailMessage:
    lines = [f"Your suggestion \"{title}\" {SUGGESTION_STATUS.get(status, 'was looked at')}."]
    if answer:
        lines.append(f"Answer: {answer}")
    return _render(to, "An answer to your suggestion", lines, f"{_base()}/admin/suggestions",
                   "Open my suggestions", _notice_outro(institution_name))


def registration_decision(
    to: str, *, institution_name: str, college_code: str | None, approved: bool,
) -> EmailMessage:
    if approved:
        return _render(to, f"Your registration at {institution_name} is approved",
                       [f"{institution_name} approved your registration on {PRODUCT}.",
                        "You can now sign in with the password you chose."],
                       _student_link(college_code), "Sign in", _notice_outro(institution_name))
    return _render(to, f"Your registration at {institution_name} was not approved",
                   [f"{institution_name} did not approve your registration on {PRODUCT}.",
                    "If you think this is a mistake, contact your college."],
                   f"{_base()}/", "Open " + PRODUCT, [_IGNORE])


def deletion_decision(
    to: str, institution_name: str, *, erased: bool = False, reason: str | None = None,
) -> EmailMessage:
    """US-105: with a reason the college declined the request."""
    if reason is not None:
        return _render(to, "Your deletion request was declined",
                       [f"{institution_name} did not delete your account on {PRODUCT}.", f"Reason: {reason}"],
                       f"{_base()}/delete-account", "See my request", [])
    lines = [f"{institution_name} completed your deletion request on {PRODUCT}."]
    lines.append(
        "Your account no longer exists and you can't sign in any more." if erased
        else "Your account stays open for your other college."
    )
    lines.append("The college keeps exam answers, marks and results under your roll number.")
    return _render(to, "Your deletion request is completed", lines, f"{_base()}/", "Open " + PRODUCT, [])
