"""Email notifications.

When something new happens, the other person gets a short email: a new letter,
a reply, or a goal achieved. Letters are never put in the email, only a link.

Emails go out through Brevo's web API (HTTPS). Render's free plan blocks the
normal email (SMTP) ports, so this works on a free site too.

Needs these settings in Render (Environment):
  BREVO_API_KEY    your Brevo API key
  MAIL_FROM        the sender address you verified in Brevo
  MAIL_FROM_NAME   optional, the name shown as the sender (default "Dear You")
  SITE_URL         optional, your site's address, like https://your-site.onrender.com

Each person's email address and choices are saved in the database (table "notify_prefs").
"""
import html
import json
import logging
import os
import re
import threading
import urllib.error
import urllib.request

from sqlalchemy import text

from db import engine

log = logging.getLogger(__name__)

API_URL = "https://api.brevo.com/v3/smtp/email"
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _init():
    """Creates the table the first time the site starts."""
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS notify_prefs (
                name TEXT PRIMARY KEY,
                email TEXT NOT NULL,
                letters INTEGER NOT NULL DEFAULT 1,
                replies INTEGER NOT NULL DEFAULT 1,
                goals INTEGER NOT NULL DEFAULT 1
            )
        """))


_init()


# ---------- Settings ----------

def configured():
    """True once the Brevo key and the sender address are set in Render."""
    return bool(os.environ.get("BREVO_API_KEY", "").strip() and os.environ.get("MAIL_FROM", "").strip())


def get_prefs(name):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT email, letters, replies, goals FROM notify_prefs WHERE name = :n"),
            {"n": name},
        ).mappings().first()
    if not row:
        return {"email": "", "letters": True, "replies": True, "goals": True}
    return {
        "email": row["email"],
        "letters": bool(row["letters"]),
        "replies": bool(row["replies"]),
        "goals": bool(row["goals"]),
    }


def save_prefs(name, email, letters, replies, goals):
    """Returns None when it worked, or a message saying what to fix."""
    email = email.strip()
    if email and (len(email) > 200 or not EMAIL_RE.match(email)):
        return "That email address doesn’t look right."
    params = {
        "n": name, "e": email,
        "l": 1 if letters else 0, "r": 1 if replies else 0, "g": 1 if goals else 0,
    }
    with engine.begin() as conn:
        updated = conn.execute(
            text("""UPDATE notify_prefs SET email = :e, letters = :l, replies = :r, goals = :g
                    WHERE name = :n"""),
            params,
        ).rowcount
        if not updated:
            conn.execute(
                text("""INSERT INTO notify_prefs (name, email, letters, replies, goals)
                        VALUES (:n, :e, :l, :r, :g)"""),
                params,
            )
    return None


# ---------- Building and sending the email ----------

def _link(base, path):
    base = os.environ.get("SITE_URL", "").strip() or base or ""
    # Render serves the site over https, but Flask can report http behind its proxy
    if base.startswith("http://") and "localhost" not in base and "127.0.0.1" not in base:
        base = "https://" + base[len("http://"):]
    return base.rstrip("/") + path


def _html(heading, lines, button, url):
    h = html.escape
    paragraphs = "".join(
        f'<p style="margin:0 0 14px;font-size:16px;line-height:1.6;color:#3b3466">{h(line)}</p>'
        for line in lines
    )
    return f"""<!doctype html>
<html><body style="margin:0;padding:0;background:#efeafd;font-family:Georgia,'Times New Roman',serif">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#efeafd;padding:28px 12px"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:520px;background:#ffffff;border-radius:22px;overflow:hidden">
<tr><td style="background-color:#5a46b3;background-image:linear-gradient(135deg,#343a9a,#7a4fc4);padding:26px 28px;text-align:center">
<div style="font-size:30px;font-style:italic;color:#ffffff">Dear You</div></td></tr>
<tr><td style="padding:28px">
<h1 style="margin:0 0 14px;font-size:24px;font-style:italic;font-weight:600;color:#2b2350">{h(heading)}</h1>
{paragraphs}
<p style="margin:22px 0"><a href="{h(url, quote=True)}" style="display:inline-block;background-color:#d94a7f;background-image:linear-gradient(135deg,#ec5f8d,#b447a8);color:#ffffff;text-decoration:none;font-family:Arial,sans-serif;font-weight:700;font-size:15px;padding:13px 26px;border-radius:999px">{h(button)}</a></p>
<p style="margin:0;font-family:Arial,sans-serif;font-size:12px;color:#8b84b3">You get this because email notifications are on. You can change that any time under Notifications on the website.</p>
</td></tr></table></td></tr></table></body></html>"""


def _send(to_email, to_name, subject, body_html):
    """Sends one email. Returns None when it worked, or a message saying what went wrong."""
    payload = {
        "sender": {
            "name": os.environ.get("MAIL_FROM_NAME", "").strip() or "Dear You",
            "email": os.environ.get("MAIL_FROM", "").strip(),
        },
        "to": [{"email": to_email, "name": to_name}],
        "subject": subject,
        "htmlContent": body_html,
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "api-key": os.environ.get("BREVO_API_KEY", "").strip(),
            "accept": "application/json",
            "content-type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
        return None
    except urllib.error.HTTPError as error:
        detail = ""
        try:
            detail = json.loads(error.read().decode("utf-8")).get("message", "")
        except Exception:
            pass
        return f"the email service said {error.code}" + (f": {detail}" if detail else "")
    except Exception:
        return "couldn’t reach the email service"


def _background(to_email, to_name, subject, body_html):
    error = _send(to_email, to_name, subject, body_html)
    if error:
        log.warning("Email notification failed: %s", error)


def _notify(to_name, kind, subject, heading, lines, button, path, base):
    """Sends in the background so the page isn't slowed down. Never raises."""
    try:
        if not configured():
            return
        prefs = get_prefs(to_name)
        if not prefs["email"] or not prefs[kind]:
            return
        body = _html(heading, lines, button, _link(base, path))
        threading.Thread(
            target=_background, args=(prefs["email"], to_name, subject, body), daemon=True
        ).start()
    except Exception:
        log.exception("Couldn’t queue an email notification")


# ---------- What main.py calls ----------

def letter(to_name, from_name, letter_id, base):
    _notify(
        to_name, "letters",
        f"💌 {from_name} sent you a letter",
        f"A new letter from {from_name}",
        ["A letter is waiting for you.", "Open it whenever you’re ready."],
        "Read the letter", f"/letters/{letter_id}", base,
    )


def reply(to_name, from_name, letter_id, base):
    _notify(
        to_name, "replies",
        f"💬 {from_name} replied to a letter",
        f"{from_name} wrote back",
        ["There’s a new reply waiting for you."],
        "Read the reply", f"/letters/{letter_id}#replies", base,
    )


def goal(to_name, from_name, title, base):
    _notify(
        to_name, "goals",
        f"🎯 {from_name} achieved a goal",
        "A goal was achieved",
        [f"{from_name} ticked off “{title}”.", "Go celebrate together!"],
        "See our goals", "/goals", base,
    )


def send_test(name, base):
    """Sends a test email right now and returns a message to show on the page."""
    if not configured():
        return "Email sending isn’t set up yet. Add BREVO_API_KEY and MAIL_FROM in Render."
    email = get_prefs(name)["email"]
    if not email:
        return "Save your email address first."
    body = _html(
        "It works! 💌",
        ["Email notifications are ready. You’ll hear about new letters, replies and goals."],
        "Open the site", _link(base, "/"),
    )
    error = _send(email, name, "💌 Test email from Dear You", body)
    if error:
        return f"Couldn’t send the test email: {error}."
    return f"Test email sent to {email}. Check your inbox, and your spam folder too."