"""The shared school schedule, built automatically from the classes you add.

You add a class once (subject, time, days). The dashboard turns all the classes
into a weekly timetable. Classes are saved in the same database as the letters
(see db.py), in a table called "classes". Times are saved as HH:MM text.
"Today" and "Now" use the planner's timezone (the TIMEZONE environment variable).
"""
import re
import uuid
from datetime import datetime

from sqlalchemy import text

import planner
from db import engine

DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
SAFE_ID = re.compile(r"^[A-Za-z0-9]+$")


def _init():
    """Creates the classes table the first time the site starts."""
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS classes (
                id TEXT PRIMARY KEY,
                owner TEXT NOT NULL,
                weekday INTEGER NOT NULL,
                start_time TEXT NOT NULL,
                end_time TEXT NOT NULL,
                subject TEXT NOT NULL,
                room TEXT NOT NULL,
                notes TEXT NOT NULL,
                created TEXT NOT NULL
            )
        """))


_init()


# ---------- Times ----------

def _minutes(hhmm):
    """'13:05' becomes 785 (minutes since midnight)."""
    hours, mins = str(hhmm)[:5].split(":")
    value = int(hours) * 60 + int(mins)
    if not 0 <= value <= 24 * 60:
        raise ValueError(hhmm)
    return value


def _hm(total):
    """785 becomes ('1:05', 'PM')."""
    hours, mins = divmod(total, 60)
    suffix = "AM" if hours % 24 < 12 else "PM"
    return f"{(hours % 12) or 12}:{mins:02d}", suffix


def _label(total):
    clock, suffix = _hm(total)
    return f"{clock} {suffix}"


def _range_label(a, b):
    """'8:00 – 9:30 AM' or '11:00 AM – 1:00 PM'"""
    ta, sa = _hm(a)
    tb, sb = _hm(b)
    return f"{ta} – {tb} {sb}" if sa == sb else f"{ta} {sa} – {tb} {sb}"


# ---------- Checking what was typed ----------

def _clean(days, start, end, subject, room):
    """Returns (values, None) if everything is fine, or (None, message) if not."""
    subject = " ".join(subject.split())[:80]
    room = " ".join(room.split())[:40]
    if not subject:
        return None, "Write the subject first."

    picked = sorted({int(d) for d in days if str(d).isdigit() and 0 <= int(d) <= 6})
    if not picked:
        return None, "Pick at least one day."

    try:
        a = _minutes(start)
        b = _minutes(end)
    except ValueError:
        return None, "Pick a start and an end time."
    if b <= a:
        return None, "The end time has to be after the start time."

    return {
        "days": picked,
        "start": f"{a // 60:02d}:{a % 60:02d}",
        "end": f"{b // 60:02d}:{b % 60:02d}",
        "subject": subject,
        "room": room,
    }, None


# ---------- Building the timetable ----------

def _assign_lanes(day_items):
    """Classes that overlap in time are placed side by side."""
    cluster, cluster_end, lanes_end = [], 0, []
    for item in day_items:
        if cluster and item["a"] >= cluster_end:
            for c in cluster:
                c["lanes"] = len(lanes_end)
            cluster, cluster_end, lanes_end = [], 0, []
        for k, lane_end in enumerate(lanes_end):
            if lane_end <= item["a"]:
                lanes_end[k] = item["b"]
                item["lane"] = k
                break
        else:
            lanes_end.append(item["b"])
            item["lane"] = len(lanes_end) - 1
        cluster.append(item)
        cluster_end = max(cluster_end, item["b"])
    for c in cluster:
        c["lanes"] = len(lanes_end)


def board(who=None):
    """Everything the dashboard needs. Pass a name to see only that person's classes."""
    today = planner.today()
    now = datetime.now(planner.TZ)
    now_min = now.hour * 60 + now.minute
    today_index = today.weekday()

    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT id, owner, weekday, start_time, end_time, subject, room "
            "FROM classes ORDER BY weekday ASC, start_time ASC, owner ASC"
        )).mappings().all()

    items = []
    for r in rows:
        try:
            a = _minutes(r["start_time"])
            b = _minutes(r["end_time"])
        except ValueError:
            continue
        if b <= a or r["weekday"] not in range(7):
            continue
        items.append({
            "id": r["id"],
            "owner": r["owner"],
            "weekday": r["weekday"],
            "start": r["start_time"],
            "end": r["end_time"],
            "a": a,
            "b": b,
            "dur": b - a,
            "subject": r["subject"],
            "room": r["room"],
            "start_label": _label(a),
            "end_label": _label(b),
            "time_label": _range_label(a, b),
            "status": "",
        })

    # The hours shown always come from every class, so the grid doesn't
    # change size when you switch between Both / Maryan / Mariah.
    if items:
        range_start = min(i["a"] for i in items) // 60 * 60
        range_end = -(-max(i["b"] for i in items) // 60) * 60
    else:
        range_start, range_end = 7 * 60, 16 * 60
    if range_end - range_start < 4 * 60:
        range_end = min(24 * 60, range_start + 4 * 60)
        range_start = max(0, range_end - 4 * 60)
    span = range_end - range_start

    shown = [i for i in items if not who or i["owner"] == who]
    weekend = {i["weekday"] for i in items if i["weekday"] >= 5}
    day_numbers = [0, 1, 2, 3, 4] + [d for d in (5, 6) if d in weekend]

    days = []
    for d in day_numbers:
        day_items = sorted((i for i in shown if i["weekday"] == d), key=lambda x: (x["a"], x["b"]))
        _assign_lanes(day_items)

        seen_next = set()
        for i in day_items:
            i["top"] = round((i["a"] - range_start) * 100 / span, 3)
            i["height"] = round((i["b"] - i["a"]) * 100 / span, 3)
            i["left"] = round(i["lane"] * 100 / i["lanes"], 3)
            i["width"] = round(100 / i["lanes"], 3)
            if d == today_index:
                if i["b"] <= now_min:
                    i["status"] = "done"
                elif i["a"] <= now_min:
                    i["status"] = "now"
                elif i["owner"] not in seen_next:
                    i["status"] = "next"
                    seen_next.add(i["owner"])

        days.append({
            "index": d,
            "name": DAYS[d],
            "short": DAYS[d][:3],
            "today": d == today_index,
            "classes": day_items,
        })

    hours = []
    for h in range(range_start // 60, range_end // 60 + 1):
        hours.append({
            "label": f"{(h % 12) or 12} {'AM' if h % 24 < 12 else 'PM'}",
            "top": round((h * 60 - range_start) * 100 / span, 3),
        })

    now_top = None
    if range_start <= now_min <= range_end:
        now_top = round((now_min - range_start) * 100 / span, 3)

    return {
        "days": days,
        "hours": hours,
        "hrs": span // 60,
        "now_top": now_top,
        "today_index": today_index,
        "start_day": today_index if today_index in day_numbers else 0,
        "total": len(items),
    }


# ---------- Adding, changing, deleting ----------

def clean_values(days, start, end, subject, room):
    """Public wrapper around validation/cleaning: returns (values, error)."""
    return _clean(days, start, end, subject, room)


def add_class(owner, days, start, end, subject, room):
    """Adds the class on every ticked day. Returns None when it worked, or a message."""
    values, error = _clean(days, start, end, subject, room)
    if error:
        return error
    stamp = datetime.now(planner.TZ).isoformat()
    with engine.begin() as conn:
        for day in values["days"]:
            conn.execute(
                text("""INSERT INTO classes
                        (id, owner, weekday, start_time, end_time, subject, room, notes, created)
                        VALUES (:id, :owner, :weekday, :t_start, :t_end, :subject, :room, '', :created)"""),
                {
                    "id": uuid.uuid4().hex,
                    "owner": owner,
                    "weekday": day,
                    "t_start": values["start"],
                    "t_end": values["end"],
                    "subject": values["subject"],
                    "room": values["room"],
                    "created": stamp,
                },
            )
    return None


def update_class(class_id, owner, day, start, end, subject, room):
    """Changes one class. Returns None when it worked, or a message."""
    if not SAFE_ID.match(class_id):
        return "That class couldn’t be found."
    values, error = _clean([day], start, end, subject, room)
    if error:
        return error
    with engine.begin() as conn:
        conn.execute(
            text("""UPDATE classes
                    SET owner = :owner, weekday = :weekday, start_time = :t_start,
                        end_time = :t_end, subject = :subject, room = :room
                    WHERE id = :id"""),
            {
                "id": class_id,
                "owner": owner,
                "weekday": values["days"][0],
                "t_start": values["start"],
                "t_end": values["end"],
                "subject": values["subject"],
                "room": values["room"],
            },
        )
    return None


def delete_class(class_id):
    if not SAFE_ID.match(class_id):
        return
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM classes WHERE id = :id"), {"id": class_id})


# ---------- Details used for email notifications ----------

def time_label(start, end):
    """('08:00', '09:30') becomes '8:00 – 9:30 AM'."""
    return _range_label(_minutes(start), _minutes(end))


def days_label(days):
    """([0, 2, 4]) becomes 'Monday, Wednesday & Friday'."""
    ordered = sorted({int(d) for d in days if str(d).lstrip("-").isdigit() and 0 <= int(d) <= 6})
    names = [DAYS[d] for d in ordered]
    if not names:
        return "—"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} & {names[1]}"
    return ", ".join(names[:-1]) + f" & {names[-1]}"


def get_class(class_id):
    """One class row with readable day/time labels, or None if it doesn't exist."""
    if not class_id or not SAFE_ID.match(str(class_id)):
        return None
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT id, owner, weekday, start_time, end_time, subject, room "
                 "FROM classes WHERE id = :id"),
            {"id": class_id},
        ).mappings().first()
    if not row:
        return None
    weekday = row["weekday"]
    day_name = DAYS[weekday] if isinstance(weekday, int) and 0 <= weekday < len(DAYS) else ""
    try:
        span = time_label(row["start_time"], row["end_time"])
    except (ValueError, TypeError):
        span = f"{row['start_time']} – {row['end_time']}"
    return {
        "id": row["id"],
        "owner": row["owner"],
        "subject": row["subject"],
        "room": row["room"] or "",
        "day_name": day_name,
        "days_label": day_name or "—",
        "time_label": span,
    }