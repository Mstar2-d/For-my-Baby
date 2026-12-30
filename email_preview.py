"""Preview and test For My Baby's emails — no database needed.

Usage (from the project folder, using your virtual environment):

  0. First connect Gmail (one-time Google Cloud Console setup, see EMAIL_SETUP.md):
         python gmail_auth.py

  1. Save HTML previews you can open in any browser:
         python email_preview.py
     Files are written to the (git-ignored) email_previews/ folder.

  2. Check your email environment settings (secrets are never printed):
         python email_preview.py --status

  3. Send real test emails through your Gmail to confirm everything works:
         python email_preview.py --send all --to your.email@gmail.com
         python email_preview.py --send letter          (to READER_EMAIL, Mariah)
         python email_preview.py --send reply           (to WRITER_EMAIL, Maryan)
         python email_preview.py --send schedule        (both WRITER_EMAIL and READER_EMAIL)
         python email_preview.py --send monthsary       (both WRITER_EMAIL and READER_EMAIL)
"""
import argparse
import os
import sys
from pathlib import Path

from envfile import load_dotenv

load_dotenv()

import emails
import mailer

PREVIEW_DIR = Path(__file__).resolve().parent / "email_previews"


def sample_builds(site_url):
    base = (site_url or "http://127.0.0.1:5000").rstrip("/")
    if not base.startswith(("http://", "https://")):
        base = "https://" + base
    sent = emails.now_label()
    return {
        "letter": (
            "Letter (Maryan -> Mariah)",
            emails.build_letter(
                body=(
                    "My dearest Mariah,\n\n"
                    "I know today was long, so I just wanted to remind you how proud I am of you. "
                    "Even from across town, you’re the best part of my day.\n\n"
                    "Can’t wait to see you this weekend — I’m bringing your favorite milk tea."
                ),
                letter_date="Wednesday, December 30, 2026",
                sender_name="Maryan",
                recipient_name="Mariah",
                sent_label=sent,
                open_url=f"{base}/read/sample123",
            ),
        ),
        "reply": (
            "Reply (Mariah -> Maryan)",
            emails.build_reply(
                reply_body=(
                    "You remembered my milk tea 😭🤍 I love you so much. "
                    "Today really was exhausting, but reading this made me smile."
                ),
                reply_number=2,
                letter_excerpt=(
                    "My dearest Mariah, I know today was long, so I just wanted to remind you "
                    "how proud I am of you…"
                ),
                letter_date="Dec 30, 2026",
                sender_name="Mariah",
                recipient_name="Maryan",
                sent_label=sent,
                open_url=f"{base}/letter/sample123#replies",
            ),
        ),
        "schedule": (
            "Schedule changed (partner -> partner)",
            emails.build_schedule(
                action="edit",
                actor_name="Mariah",
                recipient_name="Maryan",
                details={
                    "subject": "Biology Lab",
                    "owner": "Mariah",
                    "day_name": "Thursday",
                    "days_label": "Thursday",
                    "time_label": "10:30 AM – 12:00 PM",
                    "room": "Room 304 (New Science Bldg)",
                },
                before={
                    "subject": "Biology Lab",
                    "owner": "Mariah",
                    "day_name": "Wednesday",
                    "days_label": "Wednesday",
                    "time_label": "1:00 – 2:30 PM",
                    "room": "Room 204",
                },
                sent_label=sent,
                open_url=f"{base}/schedule",
            ),
        ),
        "schedule_add": (
            "Schedule class added (extra sample)",
            emails.build_schedule(
                action="add",
                actor_name="Maryan",
                recipient_name="Mariah",
                details={
                    "subject": "Calculus II",
                    "owner": "Maryan",
                    "day_name": "",
                    "days_label": "Monday, Wednesday & Friday",
                    "time_label": "8:00 – 9:30 AM",
                    "room": "Engg. Hall 2B",
                },
                sent_label=sent,
                open_url=f"{base}/schedule",
            ),
        ),
        "schedule_delete": (
            "Schedule class removed (extra sample)",
            emails.build_schedule(
                action="delete",
                actor_name="Maryan",
                recipient_name="Mariah",
                details={
                    "subject": "PE 3 (Swimming)",
                    "owner": "Maryan",
                    "day_name": "Saturday",
                    "days_label": "Saturday",
                    "time_label": "7:00 – 8:30 AM",
                    "room": "Gym Pool",
                },
                sent_label=sent,
                open_url=f"{base}/schedule",
            ),
        ),
        "monthsary": (
            "Monthsary (sent to BOTH)",
            emails.build_monthsary(
                kind="monthsary",
                milestone_sub="6 months together",
                days_text="183",
                since_label="Jun 15, 2026",
                next_label="Next monthsary in 31 days",
                recipient_name="Mariah",
                partner_name="Maryan",
                open_url=f"{base}/schedule",
                sent_label=sent,
            ),
        ),
        "anniversary": (
            "Anniversary (extra sample)",
            emails.build_monthsary(
                kind="anniversary",
                milestone_sub="1 year together",
                days_text="365",
                since_label="Jun 15, 2025",
                next_label="Next monthsary in 30 days",
                recipient_name="Maryan",
                partner_name="Mariah",
                open_url=f"{base}/schedule",
                sent_label=sent,
            ),
        ),
    }


def write_previews(site_url):
    builds = sample_builds(site_url)
    PREVIEW_DIR.mkdir(exist_ok=True)
    saved = []
    for key, (label, built) in builds.items():
        path = PREVIEW_DIR / f"{key}.html"
        path.write_text(built["html"], encoding="utf-8")
        saved.append((path, label, built["subject"]))
    index_rows = "".join(
        f'<li><a href="{p.name}" target="_blank">{label}</a>'
        f'<br><small style="color:#7a6070">Subject: {subj}</small></li>'
        for p, label, subj in saved
    )
    index_html = (
        '<!doctype html><html><head><meta charset="utf-8"><title>Email previews</title>'
        '<style>body{font-family:Arial,sans-serif;max-width:640px;margin:40px auto;padding:0 20px;'
        'color:#3a2233}li{margin-bottom:14px;font-weight:bold}a{color:#b82962}</style></head><body>'
        '<h1>For My Baby — Email Design Previews</h1>'
        f'<ol>{index_rows}</ol></body></html>'
    )
    (PREVIEW_DIR / "index.html").write_text(index_html, encoding="utf-8")
    return PREVIEW_DIR / "index.html"


def print_status():
    st = mailer.status()
    print("Email configuration status")
    print("-" * 56)
    print(f"  Enabled:              {st['enabled']}")
    print(f"  Provider:             {st['provider']}")
    if st["provider"] in ("gmail", "(none configured)"):
        print(f"  GOOGLE_CLIENT_ID:     {'set (…' + os.environ.get('GOOGLE_CLIENT_ID', '').strip()[-12:] + ')' if st['gmail_client_id_set'] else 'NOT SET'}")
        print(f"  GOOGLE_CLIENT_SECRET: {'set (' + str(len(os.environ.get('GOOGLE_CLIENT_SECRET', '').strip())) + ' chars)' if st['gmail_client_secret_set'] else 'NOT SET'}")
        print(f"  GOOGLE_REFRESH_TOKEN: {'set (' + str(len(os.environ.get('GOOGLE_REFRESH_TOKEN', '').strip())) + ' chars)' if st['gmail_refresh_token_set'] else 'NOT SET'}")
    if st["provider"] == "brevo":
        print(f"  Brevo API key:        {'set' if st['brevo_key_set'] else 'NOT SET'}")
    print(f"  EMAIL_FROM:           {st['from_email']} (name: {st['from_name']})")
    print(f"  WRITER_EMAIL:         {st['writer_email']}  (Maryan)")
    print(f"  READER_EMAIL:         {st['reader_email']}  (Mariah)")
    print(f"  SITE_URL:             {st['site_url']}")
    print(f"  CRON_SECRET:          {'set' if st['cron_secret_set'] else 'not set (optional)'}")
    if not st["enabled"]:
        print("\nEmails are OFF. Connect Gmail by running:  python gmail_auth.py")
    elif st["provider"] == "gmail" and not st["gmail_client_secret_set"]:
        print("\nNote: GOOGLE_CLIENT_SECRET is empty. Set it to the Client secret from your Desktop OAuth client for best compatibility.")
    return st


def run_sends(which, to_override, site_url):
    builds = sample_builds(site_url)
    writer_to = os.environ.get("WRITER_EMAIL", "").strip()
    reader_to = os.environ.get("READER_EMAIL", "").strip()

    # (template_key, [(to_email, to_name), ...])
    default_targets = {
        "letter": ("letter", [(reader_to, "Mariah")]),
        "reply": ("reply", [(writer_to, "Maryan")]),
        "schedule": ("schedule", [(reader_to, "Mariah"), (writer_to, "Maryan")]),
        "monthsary": ("monthsary", [(reader_to, "Mariah"), (writer_to, "Maryan")]),
    }

    if which == "all":
        jobs = list(default_targets.values())
    else:
        jobs = [default_targets[which]]

    sent_count, fail_count = 0, 0
    seen_pairs = set()
    for tpl_key, targets in jobs:
        _, built = builds[tpl_key]
        subject = f"[Test] {built['subject']}"
        for to_email, to_name in targets:
            if to_override:
                to_email, to_name = to_override, ""
            pair = (tpl_key, to_email.lower())
            if pair in seen_pairs:
                continue
            seen_pairs.add(pair)
            label_to = mailer.mask_email(to_email) if to_email else "(missing — set WRITER_EMAIL / READER_EMAIL)"
            print(f"\nSending {tpl_key} sample to {label_to} …")
            ok, reason = mailer.send_now(
                to_email=to_email,
                subject=subject,
                html_body=built["html"],
                text_body=built["text"],
                to_name=to_name,
                reply_to="",
                tag=f"test-{tpl_key}",
                retries=0,
            )
            if ok:
                sent_count += 1
                print("  ✔ Sent! Check the inbox (and Spam/Promotions the first time).")
            else:
                fail_count += 1
                print(f"  ✘ Failed: {reason}")

    print(f"\nDone: {sent_count} sent, {fail_count} failed.")
    return 0 if fail_count == 0 else 1


def main():
    parser = argparse.ArgumentParser(description="Preview or test For My Baby emails.")
    parser.add_argument(
        "--send",
        choices=["all", "letter", "reply", "schedule", "monthsary"],
        help="Actually send test emails via your configured provider (otherwise only saves HTML previews).",
    )
    parser.add_argument("--to", help="Send all test emails to this single address instead of default recipients.")
    parser.add_argument("--status", action="store_true", help="Print email configuration status and exit.")
    parser.add_argument(
        "--site-url",
        default=os.environ.get("SITE_URL", "http://127.0.0.1:5000"),
        help="Base URL used for links inside the preview emails.",
    )
    args = parser.parse_args()

    if args.status:
        print_status()
        return 0

    index_path = write_previews(args.site_url)
    print(f"HTML previews saved in: {index_path.parent}")
    print(f"Open this file in your browser to view them all: {index_path}\n")
    st = print_status()

    if args.send:
        if not st["enabled"]:
            print("\nNothing was sent. Connect Gmail first by running:  python gmail_auth.py")
            print("That one command signs you into Google and saves all the Gmail keys to .env for you.")
            return 2
        print("\nSending real test emails…")
        return run_sends(args.send, args.to, args.site_url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
