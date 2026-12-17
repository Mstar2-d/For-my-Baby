import hmac
import os
import random
import uuid
from datetime import datetime
from functools import wraps

from flask import (
    Flask, Response, abort, flash, redirect, render_template, request, session, url_for,
)

import db
import drive_store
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
    d = datetime.now()
    return f"{d.strftime('%A, %B')} {d.day}, {d.year}"


def short_date():
    d = datetime.now()
    return f"{d.strftime('%b')} {d.day}, {d.year}"


def role_for_password(password):
    """Returns 'writer' or 'reader' if the password matches, otherwise None."""
    match = None
    for saved, role in PASSWORDS.items():
        # Check every password so the response time doesn't give hints
        if hmac.compare_digest(password.encode(), saved.encode()):
            match = role
    return match


def login_required(view):
    """Lets in anyone who is logged in (Maryan or Mariah)."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if session.get("role") not in ("writer", "reader"):
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(role):
    """Only lets the given role in. Everyone else is sent where they belong."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            current = session.get("role")
            if current is None:
                return redirect(url_for("login"))
            if current != role:
                return redirect(url_for("home"))
            return view(*args, **kwargs)
        return wrapped
    return decorator


def who_is_logged_in():
    return MY_NAME if session.get("role") == "writer" else HER_NAME


def other_name():
    """The person you write to: Maryan writes to Mariah, and Mariah writes to Maryan."""
    return HER_NAME if who_is_logged_in() == MY_NAME else MY_NAME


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
    if session.get("role") in ("writer", "reader"):
        return redirect(url_for("schedule_page"))

    error = None
    if request.method == "POST":
        role = role_for_password(request.form.get("password", ""))
        if role:
            session.clear()
            session["role"] = role
            return redirect(url_for("schedule_page"))
        error = "That password doesn’t match. Try again."

    return render_template("login.html", error=error)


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
    return render_template(
        "schedule.html",
        board=timetable.board(WHO_FILTERS.get(view)),
        together=together.info(),
        view=view,
        tabs=[("", "Both"), ("maryan", MY_NAME), ("mariah", HER_NAME)],
        names=[MY_NAME, HER_NAME],
        day_names=timetable.DAYS,
        me=who_is_logged_in(),
    )


@app.post("/schedule/add")
@login_required
def schedule_add():
    error = timetable.add_class(
        class_owner(),
        request.form.getlist("day"),
        request.form.get("start", ""),
        request.form.get("end", ""),
        request.form.get("subject", ""),
        request.form.get("room", ""),
    )
    if error:
        flash(error)
    return redirect(schedule_url())


@app.post("/schedule/edit/<class_id>")
@login_required
def schedule_edit(class_id):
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
        flash(error)
    return redirect(schedule_url())


@app.post("/schedule/delete/<class_id>")
@login_required
def schedule_delete(class_id):
    timetable.delete_class(class_id)
    return redirect(schedule_url())


# ---------- Letters (Maryan and Mariah write to each other) ----------

@app.get("/letters")
@login_required
def letters_home():
    me = who_is_logged_in()
    everything = db.load_letters()
    return render_template(
        "letters.html",
        inbox=[l for l in everything if l["to"] == me],
        sent=[l for l in everything if l["sender"] == me],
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


@app.post("/save")
@login_required
def save_letter():
    letter = form_letter()
    if not letter["body"].strip():
        return compose(letter, message="Write a few words before sealing")

    # You can only change letters you wrote yourself
    existing = db.get_letter(letter["id"]) if letter["id"] else None
    is_new = existing is None or existing["sender"] != letter["sender"]
    if existing and is_new:
        letter["id"] = ""

    letter["id"] = letter["id"] or uuid.uuid4().hex[:10]
    letter["date"] = short_date()
    db.save_letter(letter)

    # Tell the other person about a new letter (not about a small change to an old one)
    if is_new:
        notify.letter(letter["to"], letter["sender"], letter["id"], request.url_root)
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
    letter = db.get_letter(letter_id)
    if letter and letter["sender"] == who_is_logged_in():
        db.delete_letter(letter_id)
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
        flash("Write the task first.")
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
    return redirect(url_for("planner_page"))


@app.post("/planner/clear-done")
@login_required
def planner_clear():
    planner.clear_done()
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
        query="",
        me=who_is_logged_in(),
    )


@app.post("/movies/add")
@login_required
def movies_add():
    if not movies.add_movie(request.form.get("title", ""), who_is_logged_in()):
        flash("Write the movie first.")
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
        flash(error)
    return redirect(url_for("movies_page"))


@app.post("/movies/review/delete/<review_id>")
@login_required
def movie_review_delete(review_id):
    movies.delete_review(review_id, who_is_logged_in())
    return redirect(url_for("movies_page"))


@app.post("/movies/delete/<movie_id>")
@login_required
def movie_delete(movie_id):
    movies.delete_movie(movie_id)
    return redirect(url_for("movies_page"))


# ---------- Series and episode tracker (Maryan and Mariah) ----------

@app.get("/movies/series/search")
@login_required
def series_search():
    query = request.args.get("title", "").strip()[:80]
    if not query:
        flash("Write the series name first.")
        return redirect(url_for("movies_page"))
    try:
        results = series.search(query)
    except series.LookupFailed:
        flash("Couldn’t reach the TV database right now. Please try again in a moment.")
        return redirect(url_for("movies_page"))
    if not results:
        flash(f"No series found for “{query}”. Try another spelling.")
        return redirect(url_for("movies_page"))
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
        flash(error)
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
    flash(series.refresh_show(show_id))
    return redirect(url_for("movies_page"))


@app.post("/movies/series/delete/<show_id>")
@login_required
def series_delete(show_id):
    series.delete_show(show_id)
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
        flash(error)
    return redirect(url_for("movies_page"))


@app.post("/movies/series/review/delete/<review_id>")
@login_required
def series_review_delete(review_id):
    series.delete_review(review_id, who_is_logged_in())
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
        flash("Couldn’t reach the gallery right now. Please try again in a moment.")
    return render_template("gallery.html", photos=photos)


@app.post("/gallery/upload")
@login_required
def upload_photos():
    who = who_is_logged_in()
    caption = request.form.get("caption", "")
    files = [f for f in request.files.getlist("photos") if f and f.filename]
    if not files:
        flash("Choose at least one photo first.")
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
            flash("Couldn’t save to the gallery. Please try again in a moment.")
            return redirect(url_for("gallery"))

    if added:
        flash(f"{added} {'photo' if added == 1 else 'photos'} added.")
    if skipped:
        flash(f"{skipped} skipped. Only JPG, PNG or WebP photos up to {drive_store.MAX_MB} MB work.")
    return redirect(url_for("gallery"))


@app.post("/gallery/caption/<photo_id>")
@login_required
def caption_photo(photo_id):
    try:
        drive_store.set_caption(photo_id, request.form.get("caption", ""))
    except Exception:
        app.logger.exception("Could not save a caption")
        flash("Couldn’t save that caption. Please try again.")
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
    except Exception:
        app.logger.exception("Could not delete a photo")
        flash("Couldn’t delete that photo. Please try again.")
    return redirect(url_for("gallery"))


@app.errorhandler(413)
def too_big(error):
    flash("That upload is too large. Try fewer or smaller photos at a time.")
    return redirect(url_for("gallery"))


if __name__ == "__main__":
    app.run(debug=True)