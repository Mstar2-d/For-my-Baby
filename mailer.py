"""Email delivery for For My Baby.

Uses only Python's standard library (no extra pip packages needed).
Sends over HTTPS port 443, so it works on Render's free plan (which blocks SMTP ports).

Default provider — Gmail API via Google Cloud Console OAuth 2.0 (run `gmail_auth.py` once):
    GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN,
    EMAIL_FROM (the exact Gmail address that authorized access)

Optional fallback providers (set EMAIL_PROVIDER to pick one explicitly):
- Brevo (HTTPS API):  BREVO_API_KEY, EMAIL_FROM (verified sender in Brevo)
- Resend (HTTPS API): RESEND_API_KEY, EMAIL_FROM (needs a verified domain to email others)
- Any SMTP server (paid Render plans / local only — free Render blocks SMTP ports):
    SMTP_HOST, SMTP_USER, SMTP_PASS, optional SMTP_PORT (default 587), EMAIL_FROM

Optional settings:
- EMAIL_PROVIDER   "gmail", "brevo", "resend" or "smtp" (otherwise auto-detected:
                   gmail -> brevo -> resend -> smtp)
- EMAIL_FROM_NAME  Display name shown in the From line (default "For My Baby")
- EMAIL_ENABLED    Set to "false" to switch emails off without removing keys

Local secrets can live in a git-ignored `.env` file next to this script.
Real environment variables (such as Render's Environment settings) always win.
"""
import base64
import json
import logging
import os
import queue
import smtplib
import socket
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr

from envfile import load_dotenv

load_dotenv()

logger = logging.getLogger("for_my_baby.mailer")

BREVO_URL = "https://api.brevo.com/v3/smtp/email"
RESEND_URL = "https://api.resend.com/emails"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GMAIL_SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
HTTP_TIMEOUT = 10

_QUEUE = queue.Queue(maxsize=200)
_WORKER_LOCK = threading.Lock()
_WORKER_THREAD = None

_GMAIL_TOKEN_LOCK = threading.Lock()
_GMAIL_TOKEN_CACHE = {"access_token": None, "expires_at": 0.0, "key": None}


class _Retryable(Exception):
    """A temporary failure worth trying once more."""


def mask_email(address):
    """Shows just enough of an email in logs to recognize it (m***n@gmail.com)."""
    address = (address or "").strip()
    if "@" not in address:
        return "(not set)" if not address else "(invalid email)"
    local, domain = address.split("@", 1)
    if len(local) <= 2:
        shown = local[:1] + "***"
    else:
        shown = local[0] + "***" + local[-1]
    return f"{shown}@{domain}"


def _has_gmail_config():
    # Treat any Google OAuth variable as intent to use Gmail so missing pieces get a specific error message
    return bool(
        os.environ.get("GOOGLE_CLIENT_ID", "").strip()
        or os.environ.get("GOOGLE_REFRESH_TOKEN", "").strip()
    )


def provider():
    """Which provider to use: 'gmail', 'brevo', 'resend', 'smtp', or None."""
    explicit = os.environ.get("EMAIL_PROVIDER", "").strip().lower()
    if explicit == "google":
        explicit = "gmail"
    if explicit in ("gmail", "brevo", "resend", "smtp"):
        return explicit
    if _has_gmail_config():
        return "gmail"
    if os.environ.get("BREVO_API_KEY", "").strip():
        return "brevo"
    if os.environ.get("RESEND_API_KEY", "").strip():
        return "resend"
    if os.environ.get("SMTP_HOST", "").strip():
        return "smtp"
    return None


def enabled():
    flag = os.environ.get("EMAIL_ENABLED", "").strip().lower()
    if flag in ("0", "false", "no", "off"):
        return False
    return provider() is not None


def sender_address():
    """Returns (name, email) for the From header, parsing 'Name <email>' if given."""
    raw = os.environ.get("EMAIL_FROM", "").strip()
    prov = provider()
    if not raw and prov == "gmail":
        raw = os.environ.get("GMAIL_USER", "").strip()
    if not raw and prov == "smtp":
        raw = os.environ.get("SMTP_USER", "").strip()
    name, email = parseaddr(raw)
    if not email:
        email = raw
    default_name = os.environ.get("EMAIL_FROM_NAME", "For My Baby").strip()[:70] or "For My Baby"
    return (name or default_name)[:70], email


def is_valid_email(address):
    address = (address or "").strip()
    return (
        3 < len(address) <= 254
        and "@" in address[1:-1]
        and " " not in address
        and "\n" not in address
        and "\r" not in address
        and address.count("@") == 1
    )


def _parse_body(raw):
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _raise_for_http_error(exc):
    status = exc.code
    try:
        raw = exc.read().decode("utf-8", errors="replace")
    except Exception:
        raw = ""
    body = _parse_body(raw)
    if status == 429 or 500 <= status < 600:
        raise _Retryable(f"HTTP {status}: {_short_error(body)}")
    return status, body


def _http_request_json(req, timeout):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.getcode()
            raw = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        return _raise_for_http_error(exc)
    except (urllib.error.URLError, TimeoutError, socket.timeout, ssl.SSLError, ConnectionError) as exc:
        reason = getattr(exc, "reason", None) or str(exc)
        raise _Retryable(f"Could not reach the server ({reason})")
    return status, _parse_body(raw)


def _http_post_json(url, headers, payload, timeout):
    """POST JSON and return (status_code, parsed_or_raw_body). Raises _Retryable on network/5xx."""
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    for key, value in headers.items():
        req.add_header(key, value)
    return _http_request_json(req, timeout)


def _http_post_form(url, form, timeout):
    """POST application/x-www-form-urlencoded (for Google's OAuth token endpoint)."""
    data = urllib.parse.urlencode(form).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    req.add_header("Accept", "application/json")
    return _http_request_json(req, timeout)


def _short_error(body, limit=240):
    if isinstance(body, dict):
        err = body.get("error")
        if isinstance(err, dict):  # Google's {"error": {"code": 400, "message": "...", "status": "..."}}
            text = str(err.get("message") or json.dumps(err, ensure_ascii=False))
        else:
            code = body.get("code") or body.get("status")
            msg = body.get("error_description") or body.get("message") or err or json.dumps(body, ensure_ascii=False)
            text = f"{code}: {msg}" if code and not str(code).isdigit() else str(msg)
    else:
        text = str(body)
    text = " ".join(text.split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _with_hint(base, hint):
    base = str(base).rstrip(".")
    hint = (hint or "").strip()
    return f"{base}. {hint}" if hint else f"{base}."


# ---------- Gmail API (Google Cloud Console OAuth 2.0) ----------


def _gmail_refresh_error_hint(body):
    err_code = body.get("error") if isinstance(body, dict) else ""
    return (
        f"Google rejected the refresh token ({err_code or 'invalid_grant'}). Common causes: "
        "the Google Cloud consent screen is still in 'Testing' mode (tokens expire after 7 days — use 'Personal' mode), "
        "the Gmail account password was changed, or access was revoked at myaccount.google.com/permissions. "
        "Fix: run `python gmail_auth.py` once on your PC to get a fresh GOOGLE_REFRESH_TOKEN and update it on Render."
    )


def _get_gmail_access_token(timeout, force_refresh=False):
    """Exchanges GOOGLE_REFRESH_TOKEN for a short-lived access token (cached ~50 minutes)."""
    client_id = os.environ.get("GOOGLE_CLIENT_ID", "").strip()
    client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()
    refresh_token = os.environ.get("GOOGLE_REFRESH_TOKEN", "").strip()
    missing = [
        name for name, val in (("GOOGLE_CLIENT_ID", client_id), ("GOOGLE_REFRESH_TOKEN", refresh_token)) if not val
    ]
    if missing:
        return None, (
            f"Google Gmail credential(s) missing: {', '.join(missing)}. "
            "Set them (run `python gmail_auth.py` on your PC to create them and copy the printed values to Render)."
        )

    cache_key = (client_id, client_secret, refresh_token)
    now = time.monotonic()
    with _GMAIL_TOKEN_LOCK:
        if (
            not force_refresh
            and _GMAIL_TOKEN_CACHE["access_token"]
            and _GMAIL_TOKEN_CACHE["key"] == cache_key
            and now < _GMAIL_TOKEN_CACHE["expires_at"]
        ):
            return _GMAIL_TOKEN_CACHE["access_token"], ""

        form = {
            "client_id": client_id,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        }
        if client_secret:
            form["client_secret"] = client_secret

        status, body = _http_post_form(GOOGLE_TOKEN_URL, form, timeout)
        if not (200 <= status < 300) or not isinstance(body, dict) or not body.get("access_token"):
            hint = _gmail_refresh_error_hint(body) if status in (400, 401) else " Check GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET."
            return None, f"Google token refresh failed (HTTP {status}): {_with_hint(_short_error(body), hint)}"

        access_token = body["access_token"]
        try:
            expires_in = int(body.get("expires_in", 3600))
        except (TypeError, ValueError):
            expires_in = 3600
        _GMAIL_TOKEN_CACHE["access_token"] = access_token
        _GMAIL_TOKEN_CACHE["expires_at"] = time.monotonic() + max(60, expires_in)
        _GMAIL_TOKEN_CACHE["key"] = cache_key
        return access_token, ""


def reset_gmail_cache():
    """Clears the cached access token (useful after updating credentials in tests/scripts)."""
    with _GMAIL_TOKEN_LOCK:
        _GMAIL_TOKEN_CACHE["access_token"] = None
        _GMAIL_TOKEN_CACHE["expires_at"] = 0.0
        _GMAIL_TOKEN_CACHE["key"] = None


def _build_mime(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr((from_name, from_email)) if from_name else from_email
    msg["To"] = formataddr((to_name, to_email)) if to_name else to_email
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid("for-my-baby")
    if is_valid_email(reply_to):
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(text_body or "", charset="utf-8")
    msg.add_alternative(html_body or "", subtype="html", charset="utf-8")
    return msg


def _send_gmail(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout):
    access_token, err = _get_gmail_access_token(timeout)
    if not access_token:
        return False, err

    msg = _build_mime(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to)
    raw_b64 = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii").rstrip("=")
    payload = {"raw": raw_b64}

    status, body = _http_post_json(
        GMAIL_SEND_URL, {"Authorization": f"Bearer {access_token}"}, payload, timeout
    )
    if status == 401:
        # Cached access token was revoked/expired early — refresh once and retry
        access_token, err = _get_gmail_access_token(timeout, force_refresh=True)
        if not access_token:
            return False, err
        status, body = _http_post_json(
            GMAIL_SEND_URL, {"Authorization": f"Bearer {access_token}"}, payload, timeout
        )

    if 200 <= status < 300:
        return True, ""

    low = _short_error(body, 800).lower()
    compact_low = low.replace("_", "").replace(" ", "")
    if status == 403 and ("ratelimit" in compact_low or "quotaexceeded" in compact_low):
        raise _Retryable(f"Gmail rate limit hit: {_short_error(body)}")

    hint = ""
    is_api_disabled = status == 403 and (
        "accessnotconfigured" in compact_low
        or "has not been used" in low
        or ("gmail" in low and "disabled" in low)
        or ("service" in low and "disabled" in low)
    )
    is_missing_scope = status == 403 and (
        "insufficient authentication scopes" in low
        or "insufficientpermissions" in compact_low
        or ("scope" in low and "insufficient" in low)
        or "oauth scope" in low
    )
    if is_api_disabled:
        hint = " The Gmail API is not enabled in your Google Cloud project. Enable it at https://console.cloud.google.com/apis/library/gmail.googleapis.com"
    elif is_missing_scope:
        hint = (
            " This OAuth token is missing Gmail send permission (gmail.send). Run `python gmail_auth.py` again "
            "and make sure you allow 'Send email on your behalf' on Google's consent screen."
        )
    elif status in (400, 403) and ("from" in low or "sender" in low or "forbidden" in low or "invalid" in low):
        hint = (
            f" Gmail sends from the account that authorized it. Make sure EMAIL_FROM ('{from_email}') is the exact "
            "Gmail address you signed in with when running `python gmail_auth.py` (and GOOGLE_REFRESH_TOKEN belongs to that same account)."
        )
    elif status == 429:
        hint = " Too many requests right now — Gmail free accounts allow up to 500 emails/day (far more than this site uses)."

    return False, f"Gmail API HTTP {status}: {_with_hint(_short_error(body), hint)}"


# ---------- Other providers (optional fallbacks) ----------


def _send_brevo(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout):
    key = os.environ.get("BREVO_API_KEY", "").strip()
    if not key:
        return False, "BREVO_API_KEY is not set."

    sender = {"email": from_email}
    if from_name:
        sender["name"] = from_name[:70]
    recipient = {"email": to_email}
    if to_name:
        recipient["name"] = to_name[:70]

    payload = {
        "sender": sender,
        "to": [recipient],
        "subject": subject[:250],
        "htmlContent": html_body,
        "textContent": text_body,
    }
    if is_valid_email(reply_to):
        payload["replyTo"] = {"email": reply_to.strip()}
    if tag:
        payload["tags"] = [tag]

    status, body = _http_post_json(
        BREVO_URL,
        {"api-key": key},
        payload,
        timeout,
    )
    if 200 <= status < 300:
        return True, ""

    hint = ""
    low = _short_error(body, 500).lower()
    if status in (401, 403) or "api-key" in low or "unauthorized" in low:
        hint = " Check BREVO_API_KEY in Render (Brevo → SMTP & API → API Keys)."
    elif status == 400 and ("sender" in low or "from" in low):
        hint = (
            f" Brevo did not accept the From address '{from_email}'. Set EMAIL_FROM to the exact sender"
            " email you verified in Brevo (Brevo → Settings → Senders, Domains, IPs → Senders)."
        )
    elif "account_under_validation" in low or "credits" in low:
        hint = " Check your Brevo account status and free daily email allowance (300/day)."
    return False, f"Brevo HTTP {status}: {_short_error(body)}.{hint}"


def _send_resend(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout):
    key = os.environ.get("RESEND_API_KEY", "").strip()
    if not key:
        return False, "RESEND_API_KEY is not set."

    from_value = f"{from_name} <{from_email}>" if from_name and "<" not in from_name else from_email
    payload = {
        "from": from_value,
        "to": [to_email],
        "subject": subject[:250],
        "html": html_body,
        "text": text_body,
    }
    if is_valid_email(reply_to):
        payload["reply_to"] = reply_to.strip()
    if tag:
        payload["tags"] = [{"name": "type", "value": tag}]

    status, body = _http_post_json(
        RESEND_URL,
        {"Authorization": f"Bearer {key}"},
        payload,
        timeout,
    )
    if 200 <= status < 300:
        return True, ""

    low = _short_error(body, 500).lower()
    hint = ""
    if (status == 403 and "testing" in low) or "own email address" in low:
        hint = (
            " Resend's free resend.dev address can only email the address you signed up to Resend with."
            " Use Gmail (GOOGLE_CLIENT_ID / GOOGLE_REFRESH_TOKEN) instead — no domain needed to email two people."
        )
    elif status in (401, 403):
        hint = " Check RESEND_API_KEY and that EMAIL_FROM uses your verified domain."
    return False, f"Resend HTTP {status}: {_short_error(body)}.{hint}"


def _send_smtp(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout):
    host = os.environ.get("SMTP_HOST", "").strip()
    if not host:
        return False, "SMTP_HOST is not set."
    try:
        port = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
    except ValueError:
        return False, "SMTP_PORT must be a number (for example 587 or 465)."

    user = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASS", "").strip()
    ssl_flag = os.environ.get("SMTP_SSL", "").strip().lower()
    use_ssl = ssl_flag in ("1", "true", "yes") or port == 465

    msg = _build_mime(to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to)

    try:
        if use_ssl:
            server = smtplib.SMTP_SSL(host, port, timeout=timeout, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=timeout)
        try:
            server.ehlo()
            if not use_ssl:
                server.starttls(context=ssl.create_default_context())
                server.ehlo()
            if user:
                server.login(user, password)
            server.send_message(msg)
        finally:
            try:
                server.quit()
            except Exception:
                pass
        return True, ""
    except smtplib.SMTPAuthenticationError as exc:
        return False, (
            f"SMTP login failed ({exc.smtp_code}). If using Gmail, set SMTP_USER to your Gmail address"
            " and SMTP_PASS to a 16-character Google App Password (not your normal Gmail password)."
        )
    except (smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected, socket.timeout, TimeoutError, OSError) as exc:
        raise _Retryable(f"SMTP connection failed ({host}:{port}): {exc}")
    except smtplib.SMTPException as exc:
        return False, f"SMTP error: {exc}"


def _attempt_send(to_email, subject, html_body, text_body, to_name, reply_to, tag, timeout):
    from_name, from_email = sender_address()
    prov = provider()
    if not prov:
        return False, (
            "Email is not configured. For Gmail, set GOOGLE_CLIENT_ID, GOOGLE_REFRESH_TOKEN and EMAIL_FROM "
            "(run `python gmail_auth.py` on your PC)."
        )
    if not from_email or not is_valid_email(from_email):
        return False, (
            "EMAIL_FROM is missing or invalid. Set EMAIL_FROM to the exact Gmail address that authorized "
            "your Google Cloud app (run `python gmail_auth.py` to set it automatically)."
        )

    if prov == "gmail":
        return _send_gmail(
            to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout
        )
    if prov == "brevo":
        return _send_brevo(
            to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout
        )
    if prov == "resend":
        return _send_resend(
            to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout
        )
    return _send_smtp(
        to_email, subject, html_body, text_body, from_name, from_email, to_name, reply_to, tag, timeout
    )


def send_now(to_email, subject, html_body, text_body, to_name="", reply_to="", tag="", timeout=HTTP_TIMEOUT, retries=1):
    """Sends one email immediately. Returns (True, "") or (False, reason). Never raises.

    retries=1 means up to 2 attempts for temporary errors (network timeouts, HTTP 429/5xx).
    Set retries=0 for short-budget calls like cron endpoints.
    """
    to_email = (to_email or "").strip()
    if not enabled():
        return False, "Email notifications are not enabled or not configured."
    if not is_valid_email(to_email):
        return False, f"Recipient email is missing or invalid ({mask_email(to_email)}). Set WRITER_EMAIL / READER_EMAIL."

    last_reason = ""
    last_retryable = False
    for attempt in range(max(0, retries) + 1):
        retryable = False
        try:
            ok, reason = _attempt_send(
                to_email, subject, html_body, text_body, to_name, reply_to, tag, timeout
            )
        except _Retryable as exc:
            ok, reason, retryable = False, str(exc), True
        except Exception as exc:  # Never let an email problem crash anything
            logger.exception("Unexpected email error while sending to %s", mask_email(to_email))
            return False, f"Unexpected email error: {exc}"

        if ok:
            logger.info("Email sent to %s (%s)", mask_email(to_email), tag or "general")
            return True, ""

        last_reason = reason
        last_retryable = retryable
        if retryable and attempt < retries:
            time.sleep(2.0)
        elif not retryable:
            break

    if last_retryable and provider() == "gmail" and "429" in last_reason:
        last_reason += " (Gmail allows up to 500 recipients/day on a free account — retry in a minute if this was a brief burst.)"

    logger.warning("Email to %s failed: %s", mask_email(to_email), last_reason)
    return False, last_reason


def _worker():
    while True:
        job = _QUEUE.get()
        try:
            send_now(**job)
        except Exception:
            logger.exception("Email worker hit an unexpected error")
        finally:
            _QUEUE.task_done()


def _ensure_worker():
    global _WORKER_THREAD
    with _WORKER_LOCK:
        if _WORKER_THREAD is None or not _WORKER_THREAD.is_alive():
            _WORKER_THREAD = threading.Thread(target=_worker, name="fmb-email-worker", daemon=True)
            _WORKER_THREAD.start()


def send_background(to_email, subject, html_body, text_body, to_name="", reply_to="", tag=""):
    """Queues an email on a background thread so the website never waits on email servers."""
    if not enabled():
        return False
    if not is_valid_email(to_email):
        logger.warning("Skipping email: invalid or missing recipient address (%s). Set WRITER_EMAIL / READER_EMAIL.", mask_email(to_email))
        return False
    _ensure_worker()
    job = {
        "to_email": to_email.strip(),
        "subject": subject,
        "html_body": html_body,
        "text_body": text_body,
        "to_name": to_name,
        "reply_to": reply_to,
        "tag": tag,
    }
    try:
        _QUEUE.put_nowait(job)
        return True
    except queue.Full:
        logger.warning("Email queue is full; skipped email to %s", mask_email(to_email))
        return False


def wait_idle(timeout=10.0):
    """Waits for queued background emails to finish (used in tests and CLI scripts)."""
    deadline = time.monotonic() + timeout
    while _QUEUE.unfinished_tasks and time.monotonic() < deadline:
        time.sleep(0.05)
    return _QUEUE.unfinished_tasks == 0


def status():
    """A safe snapshot of configuration for the CLI helper (never includes secrets)."""
    prov = provider()
    _, from_email = sender_address()
    writer_email = os.environ.get("WRITER_EMAIL", "").strip()
    reader_email = os.environ.get("READER_EMAIL", "").strip()
    return {
        "enabled": enabled(),
        "provider": prov or "(none configured)",
        "from_email": from_email or "(not set)",
        "from_name": os.environ.get("EMAIL_FROM_NAME", "For My Baby").strip() or "For My Baby",
        "gmail_client_id_set": bool(os.environ.get("GOOGLE_CLIENT_ID", "").strip()),
        "gmail_client_secret_set": bool(os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()),
        "gmail_refresh_token_set": bool(os.environ.get("GOOGLE_REFRESH_TOKEN", "").strip()),
        "brevo_key_set": bool(os.environ.get("BREVO_API_KEY", "").strip()),
        "writer_email": writer_email or "(not set)",
        "reader_email": reader_email or "(not set)",
        "site_url": os.environ.get("SITE_URL", "").strip() or "(not set)",
        "cron_secret_set": bool(os.environ.get("CRON_SECRET", "").strip()),
    }
