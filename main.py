import hmac
import os
import random
import uuid
from datetime import datetime
from functools import wraps

from flask import (
    Flask, Response, abort, flash, redirect, render_template, request, session, url_for,
)

from envfile import load_dotenv

load_dotenv()

import db
import drive_store
import emails
import mailer
import movies
import planner
import series
import timetable
import together
import goals
import notify

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "local-dev-key-change-me")
app.config["MAX_CONTENT_LENGTH"] = 40 * 1024 * 1024   # total size of one upload

HER_NAME = "Mariah"
MY_NAME = "Maryan"
MAX_REPLY = 2000   # longest reply, in characters

# The tabs on the dashboard: web address word -> whose classes to show
WHO_FILTERS = {"maryan": MY_NAME, "mariah": HER_NAME}

# The password decides who gets in.
# On Render, set WRITER_PASSWORD and READER_PASSWORD so they aren't in your code.
PASSWORDS = {
    os.environ.get("WRITER_PASSWORD", "maryan123"): "writer",   # Maryan writes the letters
    os.environ.get("READER_PASSWORD", "mariah123"): "reader",   # Mariah reads the letters
}

# Writing prompts: edit or add your own
SPARKS = [
    "Tell her about the first moment you knew.",
    "Write about a small thing she does that no one else notices.",
    "Describe how your day feels different when she’s in it.",
    "Remember a night you never want to forget.",
    "Say the thing you’re always too shy to say out loud.",
    "Tell her what you’re looking forward to, together.",
    "Thank her for something she doesn’t know changed you.",
]

# Creates the letters and replies tables the first time the site starts
db.init_db()


def long_date():
    d = datetime.now(planner.TZ)
    return f"{d.strftime('%A, %B')} {d.day}, {d.year}"


def short_date():
    d = datetime.now(planner.TZ)
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def role_for_password(password):
    """Returns 'writer' or 'reader' if the password matches, otherwise None."""
    match = None
    for saved, role in PASSWORDS.items():
        # Check every password so the response time doesn't give hints
        if hmac.compare_digest(password.encode(), saved.encode()):
            match = role
    return match


def _login_redirect():
    """Sends a signed-out visitor to log in, remembering the page they wanted (GET only)."""
    if request.method in ("GET", "HEAD"):
        raw = request.full_path[:-1] if request.full_path.endswith("?") else request.full_path
        safe = _safe_local_path(raw, "")
        if safe and safe != url_for("login"):
            return redirect(url_for("login", next=safe))
    return redirect(url_for("login"))


def login_required(view):
    """Lets in anyone who is logged in (Maryan or Mariah)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("role") not in ("writer", "reader"):
            return _login_redirect()
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    """Only lets the given role in. Everyone else is sent where they belong."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            current = session.get("role")
            if current is None:
                return _login_redirect()
            if current != role:
                return redirect(url_for("home"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def who_is_logged_in():
    return MY_NAME if session.get("role") == "writer" else HER_NAME


<<<<<<< HEAD
# ---------- In-app notification bell ----------

def _safe_local_path(target, fallback):
    """Only allows redirects back to a normal page on this site (never another website)."""
    if not isinstance(target, str) or not target:
        return fallback
    if not target.startswith("/") or target.startswith("//") or "\\" in target:
        return fallback
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in target):
        return fallback
    return target


def _preview(text, limit=64):
    clean = " ".join((text or "").split())
    return clean if len(clean) <= limit else clean[:limit - 1].rstrip() + "…"


def _mark_all_seen(role):
    if role == "reader":
        ids = [l["id"] for l in db.load_letters()]
        db.mark_seen_ids("seen_letters_reader", ids, ids)
    else:
        ids = db.all_reply_ids()
        db.mark_seen_ids("seen_replies_writer", ids, ids)


def build_bell(role):
    """Builds the items inside the bell menu. 'count' is only new letters/replies from your partner."""
    items = []
    count = 0

    if role == "reader":
        letters = db.load_letters()
        all_ids = [l["id"] for l in letters]
        seen = db.get_seen_ids("seen_letters_reader", all_ids)
        unread = [l for l in letters if l["id"] not in seen]
        count = len(unread)
        for l in unread[:8]:
            items.append({
                "tone": "rose",
                "icon": "letter",
                "title": f"New letter from {MY_NAME}",
                "sub": f"{l['date']} · {_preview(l['body'], 48)}",
                "url": url_for("read_letter", letter_id=l["id"]),
                "unread": True,
            })
        if count > 8:
            items.append({
                "tone": "rose",
                "icon": "letter",
                "title": f"See all {count} new letters",
                "sub": "Open your letters page",
                "url": url_for("read_list"),
                "unread": True,
            })
        if count == 0:
            if letters:
                l = letters[0]
                items.append({
                    "tone": "rose",
                    "icon": "letter",
                    "title": "Latest letter",
                    "sub": f"{l['date']} · {_preview(l['body'], 48)}",
                    "url": url_for("read_letter", letter_id=l["id"]),
                    "unread": False,
                })
            else:
                items.append({
                    "tone": "rose",
                    "icon": "letter",
                    "title": "No letters yet",
                    "sub": "New letters from Maryan will show up here.",
                    "url": url_for("read_list"),
                    "unread": False,
                })
    else:
        replies = db.all_replies(500)
        all_ids = db.all_reply_ids()
        seen = db.get_seen_ids("seen_replies_writer", all_ids)
        unread = [r for r in replies if r["id"] not in seen]
        count = len(unread)
        for r in unread[:8]:
            items.append({
                "tone": "pink",
                "icon": "reply",
                "title": f"New reply from {HER_NAME}",
                "sub": f"{r['date']} · {_preview(r['body'], 48)}",
                "url": url_for("open_letter", letter_id=r["letter_id"]) + "#replies",
                "unread": True,
            })
        if count > 8:
            items.append({
                "tone": "pink",
                "icon": "reply",
                "title": f"See all {count} new replies",
                "sub": "Open your letters page",
                "url": url_for("letters_home"),
                "unread": True,
            })
        if count == 0:
            if replies:
                r = replies[0]
                items.append({
                    "tone": "pink",
                    "icon": "reply",
                    "title": f"Latest reply from {HER_NAME}",
                    "sub": f"{r['date']} · {_preview(r['body'], 48)}",
                    "url": url_for("open_letter", letter_id=r["letter_id"]) + "#replies",
                    "unread": False,
                })
            else:
                items.append({
                    "tone": "pink",
                    "icon": "letter",
                    "title": f"Write to {HER_NAME}",
                    "sub": "Letters and her replies will be kept track of here.",
                    "url": url_for("letters_home"),
                    "unread": False,
                })

    # Occasion today (monthsary / anniversary)
    banner = together.info().get("banner")
    if banner:
        items.append({
            "tone": "gold",
            "icon": "heart",
            "title": banner["text"],
            "sub": banner["sub"],
            "url": url_for("schedule_page"),
            "unread": False,
        })

    # Today's schedule: happening now or next up
    board = timetable.board()
    today_day = next((d for d in board["days"] if d["today"]), None)
    if today_day:
        classes = today_day["classes"]
        active = [c for c in classes if c["status"] == "now"]
        upcoming = [c for c in classes if c["status"] == "next"]
        first = (active or upcoming or [None])[0]
        if first:
            prefix = "Happening now" if first["status"] == "now" else "Next class"
            sub = f"{first['time_label']} · {first['owner']}"
            if first["room"]:
                sub += f" · {first['room']}"
            items.append({
                "tone": "blue",
                "icon": "cal",
                "title": f"{prefix}: {first['subject']}",
                "sub": sub,
                "url": url_for("schedule_page"),
                "unread": False,
            })

    # Planner reminders
    overdue, due_today = planner.due_summary()
    if overdue or due_today:
        bits = []
        if overdue:
            bits.append(f"{overdue} overdue")
        if due_today:
            bits.append(f"{due_today} due today")
        items.append({
            "tone": "amber",
            "icon": "task",
            "title": "Planner: " + " · ".join(bits),
            "sub": "Tap to check off your shared plans.",
            "url": url_for("planner_page"),
            "unread": False,
        })

    return {"count": count, "items": items}


@app.context_processor
def inject_ui():
    role = session.get("role")
    viewer = who_is_logged_in() if role in ("writer", "reader") else ""
    raw_path = request.full_path[:-1] if request.full_path.endswith("?") else request.full_path
    back_url = _safe_local_path(raw_path, url_for("schedule_page"))
    bell = {"count": 0, "items": []}
    if viewer:
        try:
            bell = build_bell(role)
        except Exception:
            app.logger.exception("Could not build notifications")
    return {"viewer": viewer, "logged_role": role, "bell": bell, "back_url": back_url}


@app.post("/notifications/read")
@login_required
def notifications_read():
    try:
        _mark_all_seen(session.get("role"))
        flash("All caught up. Notifications marked as read.", "success")
    except Exception:
        app.logger.exception("Could not mark notifications as read")
        flash("Couldn’t update notifications right now.", "error")
    target = _safe_local_path(request.form.get("next", ""), url_for("schedule_page"))
    return redirect(target)


# ---------- Email notifications (via mailer.py + emails.py) ----------

def _email_kind_on(kind):
    flag = os.environ.get(f"EMAIL_{kind.upper()}", "true").strip().lower()
    return flag not in ("0", "false", "no", "off") and mailer.enabled()


def _person_email(person_name):
    env_name = "WRITER_EMAIL" if person_name == MY_NAME else "READER_EMAIL"
    return os.environ.get(env_name, "").strip()


def _site_base():
    """The public web address used in email buttons (SITE_URL, or the current host)."""
    base = os.environ.get("SITE_URL", "").strip().rstrip("/")
    if base:
        if not base.startswith(("http://", "https://")):
            base = "https://" + base
        return base
    try:
        url = request.url_root.rstrip("/")
    except RuntimeError:
        url = "http://127.0.0.1:5000"
    host = url.split("://", 1)[-1].split("/", 1)[0]
    if url.startswith("http://") and not host.startswith(("localhost", "127.0.0.1")):
        url = "https://" + url[len("http://"):]
    return url


def _queue_partner_email(kind, to_person, built, reply_to=""):
    if not built or not _email_kind_on(kind):
        return False
    to_email = _person_email(to_person)
    if not mailer.is_valid_email(to_email):
        env_name = "WRITER_EMAIL" if to_person == MY_NAME else "READER_EMAIL"
        app.logger.warning("Email (%s) skipped: set %s to %s's email address.", kind, env_name, to_person)
        return False
    return mailer.send_background(
        to_email=to_email,
        subject=built["subject"],
        html_body=built["html"],
        text_body=built["text"],
        to_name=to_person,
        reply_to=reply_to,
        tag=kind,
    )


def notify_new_letter(letter):
    """A brand-new letter from Maryan -> email Mariah (never on silent edits)."""
    try:
        if not _email_kind_on("letters"):
            return
        open_url = _site_base() + url_for("read_letter", letter_id=letter["id"])
        built = emails.build_letter(
            body=letter["body"],
            letter_date=letter.get("date") or long_date(),
            sender_name=MY_NAME,
            recipient_name=HER_NAME,
            sent_label=emails.now_label(),
            open_url=open_url,
        )
        # Pressing Reply in her email app writes straight back to Maryan
        _queue_partner_email("letters", HER_NAME, built, reply_to=_person_email(MY_NAME))
    except Exception:
        app.logger.exception("Could not queue new-letter email")


def notify_reply(letter, reply_body):
    """Mariah's reply -> email Maryan with the reply and a snippet of his letter."""
    try:
        if not _email_kind_on("replies"):
            return
        reply_number = len(db.replies_for(letter["id"]))
        excerpt, _ = emails._excerpt(letter["body"], 360)
        open_url = _site_base() + url_for("open_letter", letter_id=letter["id"]) + "#replies"
        built = emails.build_reply(
            reply_body=reply_body,
            reply_number=reply_number,
            letter_excerpt=excerpt,
            letter_date=letter.get("date") or "",
            sender_name=HER_NAME,
            recipient_name=MY_NAME,
            sent_label=emails.now_label(),
            open_url=open_url,
        )
        _queue_partner_email("replies", MY_NAME, built, reply_to=_person_email(HER_NAME))
    except Exception:
        app.logger.exception("Could not queue reply email")


def notify_schedule(action, actor_name, details, before=None):
    """Class added / changed / removed -> email the partner who isn't logged in."""
    try:
        if not details or not _email_kind_on("schedule"):
            return
        other = HER_NAME if actor_name == MY_NAME else MY_NAME
        open_url = _site_base() + url_for("schedule_page")
        built = emails.build_schedule(
            action=action,
            actor_name=actor_name,
            recipient_name=other,
            details=details,
            sent_label=emails.now_label(),
            open_url=open_url,
            before=before,
        )
        _queue_partner_email("schedule", other, built, reply_to=_person_email(actor_name))
    except Exception:
        app.logger.exception("Could not queue schedule email")


def _monthsary_items(preview=False):
    info = together.info()
    banner = info.get("banner")
    if banner:
        kind = banner["kind"]
        milestone_sub = banner["sub"]
    else:
        kind = "monthsary"
        months = max(1, round((info.get("days", 30) or 30) / 30.4)) or 1
        milestone_sub = f"{months} {'month' if months == 1 else 'months'} together"
    sent_label = long_date()
    open_url = _site_base() + url_for("schedule_page")
    items = []
    for recipient, partner in ((HER_NAME, MY_NAME), (MY_NAME, HER_NAME)):
        built = emails.build_monthsary(
            kind=kind,
            milestone_sub=milestone_sub,
            days_text=info.get("days_text", "—"),
            since_label=info.get("since", ""),
            next_label=info.get("next_text", ""),
            recipient_name=recipient,
            partner_name=partner,
            open_url=open_url,
            sent_label=sent_label,
            preview=preview,
        )
        items.append((recipient, built))
    return items


def maybe_send_monthsary_email(force=False):
    """Emails BOTH Maryan and Mariah on a monthsary/anniversary, once per date.

    force=True resends on demand (used by the button on the monthsary banner).
    Returns how many emails were queued.
    """
    try:
        if not _email_kind_on("monthsary"):
            return 0
        banner = together.info().get("banner")
        if not banner and not force:
            return 0

        if not force:
            can_receive = any(
                mailer.is_valid_email(_person_email(p)) for p in (MY_NAME, HER_NAME)
            )
            if not can_receive:
                return 0
            today_key = planner.today().isoformat()
            claimed = db.claim_meta_once(
                f"monthsary_email_sent:{today_key}",
                datetime.now(planner.TZ).isoformat(),
            )
            if not claimed:
                return 0

        queued = 0
        for person, built in _monthsary_items(preview=(not banner)):
            if _queue_partner_email("monthsary", person, built):
                queued += 1
        if queued:
            app.logger.info("Queued %s monthsary email(s)", queued)
        return queued
    except Exception:
        app.logger.exception("Could not send monthsary emails")
        return 0


@app.post("/monthsary/email")
@login_required
def monthsary_email_now():
    if not mailer.enabled():
        flash("Email isn’t set up yet — connect Gmail and add your Google settings on Render first.", "error")
        return redirect(schedule_url())
    queued = maybe_send_monthsary_email(force=True)
    if queued:
        flash("Monthsary email sent to both of you! 💌", "success")
    else:
        flash("Couldn’t send the monthsary email — check WRITER_EMAIL and READER_EMAIL.", "error")
    return redirect(url_for("schedule_page"))


@app.route("/cron/monthsary", methods=["GET", "POST"])
def cron_monthsary():
    """Optional morning ping from a free scheduler (e.g. cron-job.org) at ~8 AM.

    Only sends when today IS a monthsary/anniversary, and only once per date.
    """
    secret = os.environ.get("CRON_SECRET", "").strip()
    if secret:
        supplied = request.args.get("key", "") or request.headers.get("X-Cron-Key", "")
        if not hmac.compare_digest(supplied.encode(), secret.encode()):
            abort(403)
    sent = maybe_send_monthsary_email(force=False)
    return {"ok": True, "sent": sent}
=======
def other_name():
    """The person you write to: Maryan writes to Mariah, and Mariah writes to Maryan."""
    return HER_NAME if who_is_logged_in() == MY_NAME else MY_NAME
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940


def form_letter():
    return {
        "id": request.form.get("id", ""),
        "to": other_name(),
        "sender": who_is_logged_in(),
        "body": request.form.get("body", ""),
    }


def compose(letter=None, message=None):
    """The page where a letter is written (or changed)."""
    me = who_is_logged_in()
    letter = letter or {"id": "", "to": other_name(), "sender": me, "body": ""}
    return render_template(
        "write.html",
        letter=letter,
        message=message,
        today=long_date(),
        words=len(letter["body"].split()),
        me=me,
        other=other_name(),
    )


def page(letter=None, sealed=False, message=None):
    letter = letter or {"id": "", "to": HER_NAME, "sender": MY_NAME, "body": ""}
    return render_template(
        "index.html",
        letter=letter,
        letters=db.load_letters(),
        replies=db.replies_for(letter["id"]) if letter.get("id") else [],
        counts=db.reply_counts(),
        sealed=sealed,
        message=message,
        today=long_date(),
        words=len(letter["body"].split()),
        me=MY_NAME,
        her=HER_NAME,
    )


# ---------- Login ----------

@app.route("/login", methods=["GET", "POST"])
def login():
    next_url = _safe_local_path(request.values.get("next", ""), "")
    if next_url == url_for("login") or next_url.startswith(url_for("login") + "?"):
        next_url = ""

    if session.get("role") in ("writer", "reader"):
        return redirect(next_url or url_for("schedule_page"))

    error = None
    if request.method == "POST":
        role = role_for_password(request.form.get("password", ""))
        if role:
            session.clear()
            session["role"] = role
            flash(f"Welcome back, {MY_NAME if role == 'writer' else HER_NAME}!", "success")
            return redirect(next_url or url_for("schedule_page"))
        error = "That password doesn’t match. Try again."

    return render_template("login.html", error=error, next_url=next_url)


@app.get("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.get("/")
def home():
    """The front door: after logging in, the dashboard comes first."""
    if session.get("role") not in ("writer", "reader"):
        return redirect(url_for("login"))
    return redirect(url_for("schedule_page"))


# ---------- Dashboard and the automatic schedule (Maryan and Mariah) ----------

def schedule_url():
    """Goes back to the dashboard, keeping whichever tab was open."""
    view = request.form.get("view", "")
    if view in WHO_FILTERS:
        return url_for("schedule_page", who=view)
    return url_for("schedule_page")


def class_owner():
    """Whose class it is. Anything unexpected falls back to the person logged in."""
    owner = request.form.get("owner", "")
    return owner if owner in (MY_NAME, HER_NAME) else who_is_logged_in()


@app.get("/schedule")
@login_required
def schedule_page():
    view = request.args.get("who", "")
    if view not in WHO_FILTERS:
        view = ""
    draft = session.pop("class_draft", None)
    maybe_send_monthsary_email()
    return render_template(
        "schedule.html",
        board=timetable.board(WHO_FILTERS.get(view)),
        together=together.info(),
        view=view,
        tabs=[("", "Both"), ("maryan", MY_NAME), ("mariah", HER_NAME)],
        names=[MY_NAME, HER_NAME],
        day_names=timetable.DAYS,
        me=who_is_logged_in(),
        default_owner=WHO_FILTERS.get(view) or who_is_logged_in(),
        draft=draft,
    )


def _keep_class_draft(mode, error, class_id=""):
    """Keeps what the person typed so a failed class form reopens instead of losing everything."""
    session["class_draft"] = {
        "mode": mode,
        "id": class_id,
        "owner": class_owner(),
        "days": request.form.getlist("day"),
        "day": request.form.get("day", ""),
        "start": request.form.get("start", ""),
        "end": request.form.get("end", ""),
        "subject": request.form.get("subject", ""),
        "room": request.form.get("room", ""),
        "error": error,
    }


@app.post("/schedule/add")
@login_required
def schedule_add():
    owner = class_owner()
    days = request.form.getlist("day")
    start = request.form.get("start", "")
    end = request.form.get("end", "")
    subject = request.form.get("subject", "")
    room = request.form.get("room", "")
    error = timetable.add_class(owner, days, start, end, subject, room)
    if error:
        _keep_class_draft("add", error)
    else:
        session.pop("class_draft", None)
        flash("Class added to the schedule.", "success")
        values, _ = timetable.clean_values(days, start, end, subject, room)
        if values:
            notify_schedule("add", who_is_logged_in(), {
                "subject": values["subject"],
                "owner": owner,
                "day_name": timetable.days_label(values["days"]) if len(values["days"]) == 1 else "",
                "days_label": timetable.days_label(values["days"]),
                "time_label": timetable.time_label(values["start"], values["end"]),
                "room": values["room"],
            })
    return redirect(schedule_url())


@app.post("/schedule/edit/<class_id>")
@login_required
def schedule_edit(class_id):
    before = timetable.get_class(class_id)
    error = timetable.update_class(
        class_id,
        class_owner(),
        request.form.get("day", ""),
        request.form.get("start", ""),
        request.form.get("end", ""),
        request.form.get("subject", ""),
        request.form.get("room", ""),
    )
    if error:
        _keep_class_draft("edit", error, class_id)
    else:
        session.pop("class_draft", None)
        flash("Class updated.", "success")
        if before:
            after = timetable.get_class(class_id)
            notify_schedule("edit", who_is_logged_in(), after, before=before)
    return redirect(schedule_url())


@app.post("/schedule/delete/<class_id>")
@login_required
def schedule_delete(class_id):
    if timetable.SAFE_ID.match(class_id):
        details = timetable.get_class(class_id)
        timetable.delete_class(class_id)
        flash("Class removed from the schedule.", "info")
        if details:
            notify_schedule("delete", who_is_logged_in(), details)
    return redirect(schedule_url())


# ---------- Letters (Maryan and Mariah write to each other) ----------

@app.get("/letters")
@login_required
def letters_home():
<<<<<<< HEAD
    if session.get("role") == "reader":
        return redirect(url_for("read_list"))
    try:
        ids = db.all_reply_ids()
        db.mark_seen_ids("seen_replies_writer", ids, ids)
    except Exception:
        app.logger.exception("Could not update reply notifications")
    return page(sealed=request.args.get("sealed") == "1")


# ---------- Reader (Mariah) ----------

@app.get("/read")
@role_required("reader")
def read_list():
    letters = db.load_letters()
    try:
        ids = [l["id"] for l in letters]
        db.mark_seen_ids("seen_letters_reader", ids, ids)
    except Exception:
        app.logger.exception("Could not update letter notifications")
    return render_template(
        "read.html",
        letters=letters,
        letter=None,
        replies=[],
=======
    me = who_is_logged_in()
    everything = db.load_letters()
    return render_template(
        "letters.html",
        inbox=[l for l in everything if l["to"] == me],
        sent=[l for l in everything if l["sender"] == me],
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940
        counts=db.reply_counts(),
        sealed=request.args.get("sealed") == "1",
        me=me,
        other=other_name(),
    )


@app.get("/letters/write")
@login_required
def write_page():
    return compose()


@app.get("/letters/write/<letter_id>")
@login_required
def edit_letter(letter_id):
    letter = db.get_letter(letter_id)
<<<<<<< HEAD
    if not letter:
        return redirect(url_for("read_list"))
    letters = db.load_letters()
    try:
        db.mark_seen_ids("seen_letters_reader", [letter_id], [l["id"] for l in letters])
    except Exception:
        app.logger.exception("Could not update letter notifications")
    return render_template(
        "read.html",
        letters=letters,
        letter=letter,
        replies=db.replies_for(letter_id),
        counts=db.reply_counts(),
        her=HER_NAME,
        me=MY_NAME,
    )


@app.post("/reply/<letter_id>")
@role_required("reader")
def send_reply(letter_id):
    letter = db.get_letter(letter_id)
    if not letter:
        return redirect(url_for("read_list"))
    body = request.form.get("body", "").strip()[:MAX_REPLY]
    if body:
        db.add_reply(letter_id, body, short_date())
        flash("Your reply was sent.", "success")
        notify_reply(letter, body)
    else:
        flash("Write your reply first.", "error")
    return redirect(url_for("read_letter", letter_id=letter_id, _anchor="replies"))


@app.post("/reply/delete/<letter_id>/<reply_id>")
@role_required("reader")
def remove_reply(letter_id, reply_id):
    db.delete_reply(letter_id, reply_id)
    flash("Reply deleted.", "info")
    return redirect(url_for("read_letter", letter_id=letter_id, _anchor="replies"))


# ---------- Writer (Maryan) ----------

@app.get("/letter/<letter_id>")
@role_required("writer")
def open_letter(letter_id):
    letter = db.get_letter(letter_id)
    if not letter:
        return redirect(url_for("letters_home"))
    try:
        ids = db.reply_ids_for(letter_id)
        db.mark_seen_ids("seen_replies_writer", ids, db.all_reply_ids())
    except Exception:
        app.logger.exception("Could not update reply notifications")
    letter["to"] = HER_NAME
    letter["sender"] = MY_NAME
    return page(letter)
=======
    if not letter or letter["sender"] != who_is_logged_in():
        return redirect(url_for("letters_home"))
    return compose(letter)


@app.get("/letters/<letter_id>")
@login_required
def view_letter(letter_id):
    letter = db.get_letter(letter_id)
    if not letter:
        return redirect(url_for("letters_home"))
    me = who_is_logged_in()
    return render_template(
        "letter.html",
        letter=letter,
        replies=db.replies_for(letter_id),
        mine=letter["sender"] == me,
        me=me,
    )
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940


@app.post("/save")
@login_required
def save_letter():
    letter = form_letter()
    if not letter["body"].strip():
<<<<<<< HEAD
        return page(letter, message="Write a few words before sealing.")
=======
        return compose(letter, message="Write a few words before sealing")

    # You can only change letters you wrote yourself
    existing = db.get_letter(letter["id"]) if letter["id"] else None
    is_new = existing is None or existing["sender"] != letter["sender"]
    if existing and is_new:
        letter["id"] = ""
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940

    was_edit = bool(letter["id"]) and db.get_letter(letter["id"]) is not None
    letter["id"] = letter["id"] or uuid.uuid4().hex[:10]
    letter["date"] = short_date()
    db.save_letter(letter)

<<<<<<< HEAD
    # Back to a blank page so you can write the next letter
    if was_edit:
        flash("Letter updated.", "success")
        return redirect(url_for("letters_home"))
    notify_new_letter(letter)
=======
    # Tell the other person about a new letter (not about a small change to an old one)
    if is_new:
        notify.letter(letter["to"], letter["sender"], letter["id"], request.url_root)
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940
    return redirect(url_for("letters_home", sealed=1))


@app.post("/spark")
@login_required
def spark():
    letter = form_letter()
    prompt = random.choice(SPARKS)
    prefix = letter["body"].rstrip() + "\n\n" if letter["body"].strip() else ""
    letter["body"] = prefix + prompt + " "
    return compose(letter)


@app.post("/delete/<letter_id>")
@login_required
def delete_letter(letter_id):
<<<<<<< HEAD
    db.delete_letter(letter_id)
    flash("Letter and its replies deleted.", "info")
=======
    letter = db.get_letter(letter_id)
    if letter and letter["sender"] == who_is_logged_in():
        db.delete_letter(letter_id)
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940
    return redirect(url_for("letters_home"))


@app.post("/reply/<letter_id>")
@login_required
def send_reply(letter_id):
    if not db.get_letter(letter_id):
        return redirect(url_for("letters_home"))
    body = request.form.get("body", "").strip()[:MAX_REPLY]
    if body:
        db.add_reply(letter_id, body, short_date(), who_is_logged_in())
        notify.reply(other_name(), who_is_logged_in(), letter_id, request.url_root)
    else:
        flash("Write your reply first.")
    return redirect(url_for("view_letter", letter_id=letter_id, _anchor="replies"))


@app.post("/reply/delete/<letter_id>/<reply_id>")
@login_required
def remove_reply(letter_id, reply_id):
    db.delete_reply(letter_id, reply_id, who_is_logged_in())
    return redirect(url_for("view_letter", letter_id=letter_id, _anchor="replies"))

# ---------- Planner (Maryan and Mariah) ----------

@app.get("/planner")
@login_required
def planner_page():
    return render_template(
        "planner.html",
        board=planner.board(),
        today=planner.today().isoformat(),
    )


@app.post("/planner/add")
@login_required
def planner_add():
    added = planner.add_task(
        request.form.get("title", ""),
        request.form.get("due", ""),
        who_is_logged_in(),
    )
    if not added:
        flash("Write the task first.", "error")
    else:
        flash("Added to your planner.", "success")
    return redirect(url_for("planner_page"))


@app.post("/planner/toggle/<task_id>")
@login_required
def planner_toggle(task_id):
    planner.toggle_task(task_id)
    return redirect(url_for("planner_page"))


@app.post("/planner/delete/<task_id>")
@login_required
def planner_delete(task_id):
    planner.delete_task(task_id)
    flash("Task deleted.", "info")
    return redirect(url_for("planner_page"))


@app.post("/planner/clear-done")
@login_required
def planner_clear():
    planner.clear_done()
    flash("Cleared finished tasks.", "info")
    return redirect(url_for("planner_page"))


# ---------- Movie checklist (Maryan and Mariah) ----------

@app.get("/movies")
@login_required
def movies_page():
    return render_template(
        "movies.html",
        board=movies.board(),
        shows=series.board(),
        results=None,
        query=request.args.get("title", "")[:80],
        me=who_is_logged_in(),
    )


@app.post("/movies/add")
@login_required
def movies_add():
    if not movies.add_movie(request.form.get("title", ""), who_is_logged_in()):
        flash("Write the movie first.", "error")
    else:
        flash("Added to movies to watch.", "success")
    return redirect(url_for("movies_page"))


@app.post("/movies/toggle/<movie_id>")
@login_required
def movie_toggle(movie_id):
    movies.toggle_movie(movie_id)
    return redirect(url_for("movies_page"))


@app.post("/movies/review/<movie_id>")
@login_required
def movie_review(movie_id):
    error = movies.add_review(
        movie_id,
        who_is_logged_in(),
        request.form.get("rating", ""),
        request.form.get("comment", ""),
    )
    if error:
        flash(error, "error")
    else:
        flash("Review saved.", "success")
    return redirect(url_for("movies_page"))


@app.post("/movies/review/delete/<review_id>")
@login_required
def movie_review_delete(review_id):
    movies.delete_review(review_id, who_is_logged_in())
    flash("Review deleted.", "info")
    return redirect(url_for("movies_page"))


@app.post("/movies/delete/<movie_id>")
@login_required
def movie_delete(movie_id):
    movies.delete_movie(movie_id)
    flash("Movie removed.", "info")
    return redirect(url_for("movies_page"))


# ---------- Series and episode tracker (Maryan and Mariah) ----------

@app.get("/movies/series/search")
@login_required
def series_search():
    query = request.args.get("title", "").strip()[:80]
    if not query:
        flash("Write the series name first.", "error")
        return redirect(url_for("movies_page"))
    try:
        results = series.search(query)
    except series.LookupFailed:
        flash("Couldn’t reach the TV database right now. Please try again in a moment.", "error")
        return redirect(url_for("movies_page", title=query))
    if not results:
        flash(f"No series found for “{query}”. Try another spelling.", "info")
        return redirect(url_for("movies_page", title=query))
    return render_template(
        "movies.html",
        board=movies.board(),
        shows=series.board(),
        results=results,
        query=query,
        me=who_is_logged_in(),
    )


@app.post("/movies/series/add")
@login_required
def series_add():
    error = series.add_show(request.form.get("tvmaze_id", ""), who_is_logged_in())
    if error:
        flash(error, "error")
    else:
        flash("Series added to your list.", "success")
    return redirect(url_for("movies_page"))


@app.post("/movies/series/next/<show_id>")
@login_required
def series_next(show_id):
    series.mark_next(show_id)
    return redirect(url_for("movies_page"))


@app.post("/movies/series/episode/<ep_id>")
@login_required
def series_toggle(ep_id):
    series.toggle_episode(ep_id)
    return redirect(url_for("movies_page"))


@app.post("/movies/series/season/<show_id>/<int:season>/<mode>")
@login_required
def series_season(show_id, season, mode):
    series.mark_season(show_id, season, mode == "watch")
    return redirect(url_for("movies_page"))


@app.post("/movies/series/refresh/<show_id>")
@login_required
def series_refresh(show_id):
    msg = series.refresh_show(show_id) or "Already up to date."
    low = msg.lower()
    if "couldn’t" in low or "couldn't" in low:
        cat = "error"
    elif "nothing was changed" in low:
        cat = "warning"
    elif "new" in low and "episode" in low and "added" in low:
        cat = "success"
    else:
        cat = "info"
    flash(msg, cat)
    return redirect(url_for("movies_page"))


@app.post("/movies/series/delete/<show_id>")
@login_required
def series_delete(show_id):
    series.delete_show(show_id)
    flash("Series removed.", "info")
    return redirect(url_for("movies_page"))


@app.post("/movies/series/review/<show_id>")
@login_required
def series_review(show_id):
    error = series.add_review(
        show_id,
        who_is_logged_in(),
        request.form.get("rating", ""),
        request.form.get("comment", ""),
    )
    if error:
        flash(error, "error")
    else:
        flash("Review saved.", "success")
    return redirect(url_for("movies_page"))


@app.post("/movies/series/review/delete/<review_id>")
@login_required
def series_review_delete(review_id):
    series.delete_review(review_id, who_is_logged_in())
    flash("Review deleted.", "info")
    return redirect(url_for("movies_page"))

# ---------- Our goals (Maryan and Mariah) ----------

@app.get("/goals")
@login_required
def goals_page():
    return render_template(
        "goals.html",
        board=goals.board(),
        cats=goals.CATEGORIES,
        today=planner.today().isoformat(),
        me=who_is_logged_in(),
    )


@app.post("/goals/add")
@login_required
def goals_add():
    error = goals.add_goal(
        request.form.get("title", ""),
        request.form.get("category", ""),
        request.form.get("target", ""),
        who_is_logged_in(),
    )
    if error:
        flash(error)
    return redirect(url_for("goals_page"))


@app.post("/goals/toggle/<goal_id>")
@login_required
def goals_toggle(goal_id):
    if goals.toggle_goal(goal_id, who_is_logged_in()):
        flash("Goal achieved! 🎉 So proud of you two.")
        notify.goal(other_name(), who_is_logged_in(), goals.title_of(goal_id), request.url_root)
    return redirect(url_for("goals_page"))


@app.post("/goals/delete/<goal_id>")
@login_required
def goals_delete(goal_id):
    goals.delete_goal(goal_id)
    return redirect(url_for("goals_page"))

# ---------- Email notifications (Maryan and Mariah) ----------

@app.get("/notifications")
@login_required
def notify_page():
    me = who_is_logged_in()
    return render_template(
        "notifications.html",
        prefs=notify.get_prefs(me),
        ready=notify.configured(),
        me=me,
    )


@app.post("/notifications")
@login_required
def notify_save():
    error = notify.save_prefs(
        who_is_logged_in(),
        request.form.get("email", ""),
        "letters" in request.form,
        "replies" in request.form,
        "goals" in request.form,
    )
    flash(error or "Saved.")
    return redirect(url_for("notify_page"))


@app.post("/notifications/test")
@login_required
def notify_test():
    flash(notify.send_test(who_is_logged_in(), request.url_root))
    return redirect(url_for("notify_page"))

# ---------- Gallery (Maryan and Mariah) ----------

@app.get("/gallery")
@login_required
def gallery():
    try:
        photos = drive_store.list_photos()
    except Exception:
        app.logger.exception("Could not load the gallery")
        photos = []
        flash("Couldn’t reach the gallery right now. Please try again in a moment.", "error")
    return render_template("gallery.html", photos=photos)


@app.post("/gallery/upload")
@login_required
def upload_photos():
    who = who_is_logged_in()
    caption = request.form.get("caption", "")
    files = [f for f in request.files.getlist("photos") if f and f.filename]
    if not files:
        flash("Choose at least one photo first.", "error")
        return redirect(url_for("gallery"))

    added = skipped = 0
    for f in files:
        try:
            drive_store.save_photo(f.read(), who, caption)
            added += 1
        except drive_store.BadImage:
            skipped += 1
        except Exception:
            app.logger.exception("Photo upload failed")
            flash("Couldn’t save to the gallery. Please try again in a moment.", "error")
            return redirect(url_for("gallery"))

    if added:
        flash(f"{added} {'photo' if added == 1 else 'photos'} added.", "success")
    if skipped:
        flash(f"{skipped} skipped. Only JPG, PNG or WebP photos up to {drive_store.MAX_MB} MB work.", "warning")
    return redirect(url_for("gallery"))


@app.post("/gallery/caption/<photo_id>")
@login_required
def caption_photo(photo_id):
    try:
        drive_store.set_caption(photo_id, request.form.get("caption", ""))
        flash("Caption saved.", "success")
    except Exception:
        app.logger.exception("Could not save a caption")
        flash("Couldn’t save that caption. Please try again.", "error")
    return redirect(url_for("gallery"))


@app.get("/photo/<photo_id>")
@login_required
def photo(photo_id):
    try:
        data = drive_store.get_photo(photo_id)
    except Exception:
        app.logger.exception("Could not load a photo")
        data = None
    if data is None:
        abort(404)
    response = Response(data, mimetype="image/jpeg")
    response.headers["Cache-Control"] = "private, max-age=86400"
    return response


@app.post("/gallery/delete/<photo_id>")
@login_required
def delete_photo(photo_id):
    try:
        drive_store.delete_photo(photo_id)
        flash("Photo deleted.", "info")
    except Exception:
        app.logger.exception("Could not delete a photo")
        flash("Couldn’t delete that photo. Please try again.", "error")
    return redirect(url_for("gallery"))


@app.errorhandler(413)
def too_big(error):
    flash("That upload is too large. Try fewer or smaller photos at a time.", "error")
    return redirect(url_for("gallery"))


if __name__ == "__main__":
    app.run(debug=True)