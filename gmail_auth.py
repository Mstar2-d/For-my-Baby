"""One-time Google sign-in helper for Gmail notifications (Google Cloud Console).

Run this ONCE on your own PC after creating a 'Personal' mode OAuth client in
Google Cloud Console (see EMAIL_SETUP.md for the 3-minute click-by-click steps):

    .\\.venv\\Scripts\\python.exe gmail_auth.py

What it does:
  1. Opens your web browser to Google's real sign-in page (localhost loopback + PKCE).
  2. You sign in with ONE Gmail account (the one emails will be sent FROM).
  3. Receives a long-lived refresh token (Personal mode = no 7-day expiry, no warnings).
  4. Saves it to a git-ignored `.env` file so local testing works immediately.
  5. Prints the exact environment variables to copy into Render -> Environment.

Optional flags:
    --client-json "C:\\Users\\Admin\\Downloads\\client_secret_xxx.json"   use downloaded Google JSON
    --email your.sender@gmail.com        pre-select / verify this Gmail in the browser
    --writer-email maryan@gmail.com      set WRITER_EMAIL (Maryan's receiving inbox)
    --reader-email mariah@gmail.com      set READER_EMAIL (Mariah's receiving inbox)
    --test-to someone@gmail.com          send a real test email after signing in
    --send-test                          send a test email to the sender Gmail itself
    --no-save                            print the values only, don't write .env
    --no-browser                         print the Google URL instead of auto-opening a browser
"""
import argparse
import base64
import getpass
import hashlib
import http.server
import json
import os
import secrets
import sys
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

from envfile import load_dotenv, set_dotenv

load_dotenv()

import mailer  # noqa: E402  (loads .env and shares stdlib HTTP helpers)

GMAIL_SCOPE = "https://www.googleapis.com/auth/gmail.send"
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
ROOT = Path(__file__).resolve().parent


def _pkce_pair():
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
    return verifier, challenge


def _decode_id_token_email(id_token):
    """Reads the email claim from the JWT payload returned directly by Google's HTTPS token endpoint."""
    try:
        parts = (id_token or "").split(".")
        if len(parts) < 2:
            return ""
        payload_b64 = parts[1] + "=" * (-len(parts[1]) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload_b64.encode("ascii")).decode("utf-8"))
        return str(data.get("email") or "").strip()
    except Exception:
        return ""


def _ask(prompt, default=""):
    """Safe input(): returns default if stdin is closed / non-interactive (e.g. NUL or EOF)."""
    try:
        value = input(prompt)
    except (EOFError, OSError):
        return default
    return value.strip() or default


def _ask_secret(prompt):
    try:
        return getpass.getpass(prompt).strip()
    except (EOFError, OSError):
        return _ask(prompt, "")
    except Exception:
        return _ask(prompt, "")


def _extract_client_from_json(path):
    p = Path(path).expanduser()
    if not p.exists():
        raise ValueError(f"Client JSON file not found: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except ValueError as exc:
        raise ValueError(f"{p} is not valid JSON: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{p} does not look like a Google OAuth client JSON file.")
    if "installed" in data and isinstance(data["installed"], dict):
        info = data["installed"]
        return info.get("client_id", ""), info.get("client_secret", "")
    if "web" in data and isinstance(data["web"], dict):
        raise ValueError(
            "That JSON is for a 'Web application' OAuth client. Please create a 'Desktop app' OAuth client instead "
            "(in Google Cloud Console → APIs & Services → Credentials → Create Credentials → OAuth client ID → Desktop app). "
            "Desktop app clients allow this script's automatic localhost sign-in without extra redirect URI setup."
        )
    raise ValueError(f"Could not find client_id inside {p}.")


def _client_json_candidates():
    candidates = []
    for folder in (ROOT, Path.home() / "Downloads", Path.home() / "Desktop", Path.home() / "Documents"):
        if folder.exists():
            candidates.extend(folder.glob("client_secret*.json"))
            candidates.extend(folder.glob("credentials*.json"))
    return sorted(set(candidates), key=lambda x: x.stat().st_mtime, reverse=True)


def _find_client_json_in_downloads():
    for path in _client_json_candidates():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and "installed" in data and data["installed"].get("client_id"):
                return path
        except Exception:
            continue
    return None


def _find_web_client_json_for_id(client_id):
    """If this Client ID matches a downloaded 'web' (Web application) client JSON, return its path."""
    if not client_id:
        return None
    for path in _client_json_candidates():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            web = data.get("web") if isinstance(data, dict) else None
            if isinstance(web, dict) and web.get("client_id") == client_id:
                return path
        except Exception:
            continue
    return None


def _web_client_rejection(web_json_path):
    return ValueError(
        f"That Client ID belongs to a 'Web application' OAuth client (found in {web_json_path}), "
        "not a 'Desktop app' client. Web application clients reject this script's automatic localhost "
        "sign-in with 'Error 400: redirect_uri_mismatch'.\n"
        "Fix: in Google Cloud Console create a NEW OAuth client with Application type = 'Desktop app' "
        "(it has NO redirect URI box), click Download JSON, then run:\n"
        '  python gmail_auth.py --client-json "C:\\path\\to\\the_NEW_client_secret.json"'
    )


def resolve_client_credentials(args):
    """Returns (client_id, client_secret). Raises ValueError with helpful text on failure."""
    client_id = (args.client_id or "").strip()
    client_secret = (args.client_secret or "").strip()

    if args.client_json:
        client_id, client_secret = _extract_client_from_json(args.client_json)
        return client_id, client_secret

    if not client_id and os.environ.get("GOOGLE_CLIENT_ID", "").strip():
        client_id = os.environ["GOOGLE_CLIENT_ID"].strip()
        if not client_secret:
            client_secret = os.environ.get("GOOGLE_CLIENT_SECRET", "").strip()

    if not client_id:
        found = _find_client_json_in_downloads()
        if found:
            print(f"Found your downloaded Desktop credentials file: {found}")
            return _extract_client_from_json(found)

    if sys.stdin.isatty():
        if not client_id:
            print("\nPaste the OAuth Client ID and Client secret from a 'Desktop app' OAuth client.")
            print("IMPORTANT: Do NOT paste a Client ID from a 'Web application' client — that causes Error 400.")
            print('(Better: download the Desktop client\'s JSON and run --client-json "path\\to\\client_secret.json")\n')
            client_id = _ask("OAuth Client ID: ")
        if client_id and not client_secret:
            client_secret = _ask_secret("OAuth Client secret (typing is hidden): ")

    if not client_id or not client_secret:
        raise ValueError(
            "Missing Google OAuth Client ID / Client secret from a 'Desktop app' client. "
            "Download your Desktop client's JSON and pass --client-json \"path\\to\\client_secret.json\", "
            "or place it in your Downloads folder so this script finds it automatically."
        )

    web_json = _find_web_client_json_for_id(client_id)
    if web_json:
        raise _web_client_rejection(web_json)

    return client_id, client_secret


class _CallbackState:
    def __init__(self, expected_state):
        self.expected_state = expected_state
        self.code = None
        self.error = None
        self.lock = threading.Lock()


def _make_handler(cb):
    class CallbackHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass  # keep console clean

        def _reply(self, status, title, message, ok=True):
            color = "#2e7d32" if ok else "#b3261e"
            html = (
                "<!doctype html><html><head><meta charset='utf-8'>"
                "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                f"<title>{title}</title></head>"
                "<body style='margin:0;background:#f8eef4;font-family:Georgia,serif;color:#3a1f30;display:flex;"
                "min-height:100vh;align-items:center;justify-content:center;padding:20px;box-sizing:border-box'>"
                "<div style='max-width:480px;background:#fff;border-radius:20px;padding:36px;text-align:center;"
                "box-shadow:0 10px 35px rgba(90,20,50,.12);border:1px solid #efd6e2'>"
                f"<div style='font-size:44px'>💌</div><h1 style='color:{color};font-size:24px;margin:12px 0'>{title}</h1>"
                f"<p style='line-height:1.6;font-size:16px;color:#5c4352'>{message}</p></div></body></html>"
            ).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path not in ("/", "/callback"):
                self._reply(404, "Not found", "This page is only for the Google sign-in callback.", ok=False)
                return
            params = urllib.parse.parse_qs(parsed.query)
            state = params.get("state", [""])[0]
            if not state or not secrets.compare_digest(state, cb.expected_state):
                self._reply(400, "Invalid sign-in link", "Please return to PowerShell and open the link it printed.", ok=False)
                return
            with cb.lock:
                if cb.code or cb.error:
                    self._reply(200, "Already connected!", "You can close this tab.")
                    return
                if "error" in params:
                    err = params["error"][0]
                    cb.error = err
                    extra = ""
                    if err == "client_user_mismatch":
                        extra = (
                            " This is a <b>Personal mode</b> project — only the Google account that created it can sign in. "
                            "Run the command again and click <b>Use another account</b> to pick that exact Gmail address."
                        )
                    elif err == "access_denied":
                        extra = " You clicked Cancel on Google's permission screen. Run the command again and click Allow."
                    self._reply(400, "Google sign-in stopped", f"Google returned <code>{err}</code>.{extra}", ok=False)
                    return
                if "code" in params:
                    cb.code = params["code"][0]
                    self._reply(
                        200,
                        "Your Gmail is connected! 💌",
                        "You can close this browser tab now and go back to PowerShell — your setup is finishing there.",
                    )
                    return
                self._reply(400, "Missing code", "Google did not return a sign-in code. Please try again.", ok=False)

    return CallbackHandler


def run_flow(client_id, client_secret, expected_email="", no_browser=False, timeout=180):
    """Opens browser consent flow and returns (tokens_dict, error_message)."""
    code_verifier, code_challenge = _pkce_pair()
    state = secrets.token_urlsafe(24)
    cb = _CallbackState(state)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _make_handler(cb))
    server.daemon_threads = True
    server.timeout = 1.0
    port = server.server_address[1]
    redirect_uri = f"http://127.0.0.1:{port}/"

    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": f"{GMAIL_SCOPE} openid email",
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    if expected_email:
        params["login_hint"] = expected_email

    auth_url = AUTH_URL + "?" + urllib.parse.urlencode(params)

    print("\n" + "=" * 66)
    print("  Google Gmail sign-in")
    print("=" * 66)
    print("A browser window will open to accounts.google.com.")
    if expected_email:
        print(f"Sign in with: {expected_email}")
    else:
        print("Sign in with the ONE Gmail address you want emails to come FROM.")
    print("Google will ask permission to 'Send email on your behalf' — click Allow.")
    print("(It CANNOT read, delete, or modify your emails — only send them.)")
    print("Browser check: you should see a Google account sign-in page. If it immediately shows")
    print("'Error 400: redirect_uri_mismatch', your OAuth client is type 'Web application' instead")
    print("of 'Desktop app' — close that tab and create a Desktop app client instead (see EMAIL_SETUP.md).")
    print("\nIf the browser doesn't open by itself, copy and paste this link:\n")
    print(auth_url)
    print()

    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()
    if not no_browser:
        try:
            webbrowser.open(auth_url)
        except Exception:
            pass

    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline and not cb.code and not cb.error:
            time.sleep(0.2)
    finally:
        server.shutdown()
        server.server_close()

    if cb.error:
        return None, f"Google sign-in was not completed (error: {cb.error}). Run the command again and click Allow."
    if not cb.code:
        return None, (
            f"Timed out after {timeout}s waiting for Google sign-in.\n"
            "If your browser showed 'Error 400: redirect_uri_mismatch' instead of a Google sign-in page, "
            "your OAuth client is type 'Web application' (which only allows pre-registered URLs) instead of "
            "'Desktop app'. Create a 'Desktop app' OAuth client in Google Cloud Console (it has NO redirect URI "
            "box to fill in), download its JSON, and run gmail_auth.py again."
        )

    form = {
        "code": cb.code,
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
        "code_verifier": code_verifier,
    }
    if client_secret:
        form["client_secret"] = client_secret

    try:
        status, body = mailer._http_post_form(mailer.GOOGLE_TOKEN_URL, form, 20)
    except mailer._Retryable as exc:
        return None, f"Could not reach Google's token server: {exc}"

    if status != 200 or not isinstance(body, dict) or not body.get("access_token"):
        hint = ""
        err_str = json.dumps(body) if isinstance(body, (dict, list)) else str(body)
        if "redirect_uri_mismatch" in err_str or "invalid_client" in err_str:
            hint = (
                " Make sure your OAuth client in Google Cloud Console has Application type = 'Desktop app'"
                " (not 'Web application'), and that the Client ID and Client secret match."
            )
        return None, f"Could not exchange the Google sign-in code (HTTP {status}): {err_str}.{hint}"

    if not body.get("refresh_token"):
        return None, "Google did not return a refresh token. Please run gmail_auth.py again."

    return body, ""


def _test_email_html():
    return (
        "<!doctype html><html><body style='margin:0;padding:24px;background:#f8eef4;font-family:Georgia,serif;color:#3a1f30'>"
        "<div style='max-width:520px;margin:0 auto;background:#ffffff;border-radius:18px;padding:32px;"
        "border:1px solid #efd6e2;box-shadow:0 8px 24px rgba(90,20,50,.08)'>"
        "<div style='font-size:30px'>💌</div>"
        "<h2 style='margin:10px 0;color:#8e2453'>Your Gmail connection works!</h2>"
        "<p style='line-height:1.6'>This is a test email from <b>For My Baby</b>, sent straight from your Gmail through "
        "Google Cloud Console's Gmail API.</p>"
        "<p style='line-height:1.6;color:#5c4352'>Letters, replies, schedule changes, and your monthly monthsary cards "
        "will arrive just like this — no Brevo needed.</p>"
        "<p style='font-style:italic;color:#8e2453;margin-bottom:0'>— For My Baby</p>"
        "</div></body></html>"
    )


def main():
    parser = argparse.ArgumentParser(description="Connect a Gmail account via Google Cloud Console OAuth for email notifications.")
    parser.add_argument("--client-json", help="Path to downloaded Google OAuth client JSON (client_secret_....json).")
    parser.add_argument("--client-id", help="OAuth Client ID (instead of --client-json).")
    parser.add_argument("--client-secret", help="OAuth Client secret (instead of --client-json).")
    parser.add_argument("--email", help="Expected Gmail to send FROM (pre-fills Google account picker and checks you picked it).")
    parser.add_argument("--writer-email", help="Maryan's receiving email (saved to WRITER_EMAIL in .env).")
    parser.add_argument("--reader-email", help="Mariah's receiving email (saved to READER_EMAIL in .env).")
    parser.add_argument("--test-to", help="Send a real test email to this address right after signing in.")
    parser.add_argument("--send-test", action="store_true", help="Send a real test email to the sender Gmail itself.")
    parser.add_argument("--no-save", action="store_true", help="Do not write to .env (only print the values).")
    parser.add_argument("--no-browser", action="store_true", help="Print the Google sign-in link instead of opening a browser.")
    parser.add_argument("--timeout", type=int, default=180, help="Seconds to wait for browser sign-in (default 180).")
    args = parser.parse_args()

    try:
        client_id, client_secret = resolve_client_credentials(args)
    except ValueError as exc:
        print(f"\nCould not start: {exc}", file=sys.stderr)
        return 2

    if not client_id.endswith(".apps.googleusercontent.com"):
        print("Note: your Client ID doesn't end with '.apps.googleusercontent.com' — double-check you copied the OAuth Client ID correctly.")

    body, err = run_flow(
        client_id,
        client_secret,
        expected_email=(args.email or "").strip(),
        no_browser=args.no_browser,
        timeout=args.timeout,
    )
    if err:
        print(f"\nSign-in failed: {err}", file=sys.stderr)
        return 1

    refresh_token = body["refresh_token"].strip()
    authorized_email = _decode_id_token_email(body.get("id_token", ""))
    if not authorized_email:
        # Fallback: read email from id_token-less tokeninfo (rare when openid email scopes were granted)
        try:
            req_status, info = mailer._http_request_json(
                mailer.urllib.request.Request(
                    "https://oauth2.googleapis.com/tokeninfo?access_token=" + urllib.parse.quote(body["access_token"])
                ),
                15,
            )
            if req_status == 200 and isinstance(info, dict):
                authorized_email = str(info.get("email", "")).strip()
        except Exception:
            pass

    # Verify the refresh token itself can mint an access token right now
    try:
        v_status, v_body = mailer._http_post_form(
            mailer.GOOGLE_TOKEN_URL,
            {
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            20,
        )
    except mailer._Retryable as exc:
        print(f"\nCould not verify refresh token over network: {exc}", file=sys.stderr)
        return 1
    if v_status != 200 or not isinstance(v_body, dict) or not v_body.get("access_token"):
        print(f"\nThe new refresh token failed verification: {json.dumps(v_body)}", file=sys.stderr)
        return 1

    print("\n✔ Google verified your sign-in and your refresh token works!")

    # Detect Google attaching a time-based expiry (e.g. 7 days in Testing mode)
    rt_exp = body.get("refresh_token_expires_in")
    if rt_exp:
        try:
            days = int(rt_exp) / 86400.0
            if days <= 8:
                print(
                    f"\n⚠ WARNING: Google attached an expiration of ~{days:.0f} days to this token!\n"
                    "  That happens when your Google Cloud project uses Audience = External with Publishing status = 'Testing'.\n"
                    "  To get a token that does NOT expire every 7 days, create your OAuth client with 'Personal' mode:\n"
                    "  https://console.cloud.google.com/auth/overview/personal\n"
                    "  (Save this project URL in EMAIL_SETUP.md — then run gmail_auth.py again with that project's Client ID.)"
                )
        except (TypeError, ValueError):
            pass

    expected = (args.email or "").strip().lower()
    if expected and authorized_email and expected != authorized_email.lower():
        print(
            f"\n⚠ Heads up: you asked for {expected}, but signed in to Google with {authorized_email}.\n"
            f"  Emails will be sent FROM {authorized_email} (Google only sends from the account that authorized)."
        )

    if not authorized_email:
        authorized_email = (args.email or "").strip() or os.environ.get("EMAIL_FROM", "").strip()
    if not authorized_email and sys.stdin.isatty():
        authorized_email = _ask("Type the exact Gmail address you just signed in with: ")
    if not authorized_email:
        print("\nCould not determine your Gmail address. Re-run with --email your.gmail@gmail.com", file=sys.stderr)
        return 1

    updates = {
        "EMAIL_PROVIDER": "gmail",
        "EMAIL_FROM": authorized_email,
        "GOOGLE_CLIENT_ID": client_id,
        "GOOGLE_CLIENT_SECRET": client_secret,
        "GOOGLE_REFRESH_TOKEN": refresh_token,
    }

    writer_email = (args.writer_email or "").strip()
    reader_email = (args.reader_email or "").strip()
    if sys.stdin.isatty():
        if not writer_email and not os.environ.get("WRITER_EMAIL", "").strip():
            writer_email = _ask(f"\nMaryan's email address (receives replies) [default {authorized_email}]: ", authorized_email)
        if not reader_email and not os.environ.get("READER_EMAIL", "").strip():
            reader_email = _ask("Mariah's email address (receives letters) [enter to fill in later]: ")
    if writer_email:
        updates["WRITER_EMAIL"] = writer_email
    if reader_email:
        updates["READER_EMAIL"] = reader_email

    if not args.no_save:
        set_dotenv(updates, ROOT / ".env")
        print(f"\nSaved to {ROOT / '.env'} (git-ignored — never committed).")
    else:
        os.environ.update(updates)

    mailer.reset_gmail_cache()
    os.environ.update(updates)

    print("\n" + "=" * 66)
    print("  ADD THESE ENVIRONMENT VARIABLES ON RENDER")
    print("  Render Dashboard → your web service → Environment → Add Environment Variable")
    print("=" * 66)
    render_lines = [
        "EMAIL_PROVIDER=gmail",
        f"EMAIL_FROM={updates['EMAIL_FROM']}",
        f"GOOGLE_CLIENT_ID={client_id}",
        f"GOOGLE_CLIENT_SECRET={client_secret}",
        f"GOOGLE_REFRESH_TOKEN={refresh_token}",
    ]
    for line in render_lines:
        print(line)
    writer_disp = writer_email or os.environ.get("WRITER_EMAIL", "").strip() or "<Maryan's email address>"
    reader_disp = reader_email or os.environ.get("READER_EMAIL", "").strip() or "<Mariah's email address>"
    print("\nAlso make sure these are set on Render:")
    print(f"  WRITER_EMAIL = {writer_disp}")
    print(f"  READER_EMAIL = {reader_disp}")
    site_url = os.environ.get("SITE_URL", "").strip()
    print(f"  SITE_URL     = {site_url or 'https://<your-app-name>.onrender.com'}")
    print("\nKeep these secret: never paste them into code, GitHub, or chat. Never commit .env.")

    test_to = (args.test_to or "").strip()
    do_test = bool(test_to) or args.send_test
    if not test_to and not args.send_test and sys.stdin.isatty():
        answer = _ask(f"\nSend a test email to {authorized_email} right now to prove it works? [Y/n]: ", "y").lower()
        do_test = answer in ("", "y", "yes")
        test_to = authorized_email
    if args.send_test and not test_to:
        test_to = authorized_email

    if do_test:
        print(f"\nSending a test email to {mailer.mask_email(test_to)} via Gmail API…")
        ok, reason = mailer.send_now(
            to_email=test_to,
            subject="[Test] For My Baby — Gmail is connected! 💌",
            html_body=_test_email_html(),
            text_body="Your Gmail connection works! For My Baby can now send you emails via Google Cloud Console's Gmail API.",
            to_name="",
            tag="gmail-setup-test",
            retries=0,
        )
        if ok:
            print("✔ Test email sent! Check that inbox (and Spam/Promotions the first time, then mark 'Not spam').")
        else:
            print(f"✘ Test email failed: {reason}")
            print("Your credentials were still saved — fix the issue above and run: .\\.venv\\Scripts\\python.exe email_preview.py --send all")
            return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
