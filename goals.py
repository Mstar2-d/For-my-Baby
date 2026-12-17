"""Our goals: a shared checklist.

Goals are saved in the same database as the letters (see db.py), in a table
called "goals". Dates are saved as YYYY-MM-DD text, so sorting by date works.
"""
import re
import uuid
from datetime import date, datetime

from sqlalchemy import text

import planner
from db import engine

# key -> (name shown, emoji). The order here is the order in the menu.
CATEGORIES = {
    "together": ("Together", "💞"),
    "travel": ("Travel", "✈️"),
    "savings": ("Savings", "💰"),
    "school": ("School", "🎓"),
    "health": ("Health", "💪"),
    "fun": ("Fun", "🎉"),
}

SAFE_ID = re.compile(r"^[A-Za-z0-9]+$")
MAX_TITLE = 160


def _init():
    """Creates the goals table the first time the site starts."""
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS goals (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                category TEXT NOT NULL,
                target TEXT NOT NULL,
                done INTEGER NOT NULL DEFAULT 0,
                added_by TEXT NOT NULL,
                done_by TEXT NOT NULL,
                done_on TEXT NOT NULL,
                created TEXT NOT NULL
            )
        """))


_init()


# ---------- Dates ----------

def _pretty(iso):
    try:
        d = date.fromisoformat(iso)
        return f"{d.strftime('%b')} {d.day}, {d.year}"
    except (TypeError, ValueError):
        return ""


def _due(iso, today):
    """The target date with a countdown, or None if the goal has no date."""
    try:
        d = date.fromisoformat(iso)
    except (TypeError, ValueError):
        return None
    n = (d - today).days
    if n == 0:
        words = "due today"
    elif n == 1:
        words = "due tomorrow"
    elif n > 1:
        words = f"in {n} days"
    elif n == -1:
        words = "1 day overdue"
    else:
        words = f"{-n} days overdue"
    return {"date": _pretty(iso), "text": words, "late": n < 0}


# ---------- What main.py uses ----------

def board():
    """Everything the goals page needs."""
    today = planner.today()
    with engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT id, title, category, target, done, added_by, done_by, done_on, created FROM goals"
        )).mappings().all()

    def make(r):
        name, emoji = CATEGORIES.get(r["category"], ("Other", "⭐"))
        item = {
            "id": r["id"],
            "title": r["title"],
            "category": name,
            "emoji": emoji,
            "by": r["added_by"],
            "done": bool(r["done"]),
        }
        if r["done"]:
            when = _pretty(r["done_on"])
            who = f" by {r['done_by']}" if r["done_by"] else ""
            item["achieved"] = f"Achieved {when}{who}".strip()
            item["due"] = None
        else:
            item["achieved"] = ""
            item["due"] = _due(r["target"], today)
        return item

    open_rows = sorted(
        (r for r in rows if not r["done"]),
        key=lambda r: (r["target"] == "", r["target"], r["created"]),
    )
    done_rows = sorted(
        (r for r in rows if r["done"]),
        key=lambda r: (r["done_on"], r["created"]),
        reverse=True,
    )

    total = len(rows)
    done_count = len(done_rows)
    return {
        "open": [make(r) for r in open_rows],
        "done": [make(r) for r in done_rows],
        "total": total,
        "done_count": done_count,
        "open_count": total - done_count,
        "percent": round(done_count * 100 / total) if total else 0,
    }


def add_goal(title, category, target, who):
    """Returns None when it worked, or a message saying what to fix."""
    title = " ".join(title.split())[:MAX_TITLE]
    if not title:
        return "Write the goal first."
    if category not in CATEGORIES:
        category = "together"
    try:
        target = date.fromisoformat(target).isoformat()
    except (TypeError, ValueError):
        target = ""

    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO goals
                    (id, title, category, target, done, added_by, done_by, done_on, created)
                    VALUES (:id, :title, :category, :target, 0, :who, '', '', :created)"""),
            {
                "id": uuid.uuid4().hex,
                "title": title,
                "category": category,
                "target": target,
                "who": who,
                "created": datetime.now(planner.TZ).isoformat(),
            },
        )
    return None


def toggle_goal(goal_id, who):
    """Ticks or unticks a goal. Returns True if it is now achieved, False if not."""
    if not SAFE_ID.match(goal_id):
        return False
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT done FROM goals WHERE id = :id"), {"id": goal_id}
        ).first()
        if not row:
            return False
        now_done = not row[0]
        conn.execute(
            text("UPDATE goals SET done = :d, done_by = :by, done_on = :on WHERE id = :id"),
            {
                "id": goal_id,
                "d": 1 if now_done else 0,
                "by": who if now_done else "",
                "on": planner.today().isoformat() if now_done else "",
            },
        )
    return now_done


def delete_goal(goal_id):
    if not SAFE_ID.match(goal_id):
        return
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM goals WHERE id = :id"), {"id": goal_id})

def title_of(goal_id):
    """The wording of one goal (used in the email)."""
    if not SAFE_ID.match(goal_id):
        return ""
    with engine.connect() as conn:
        row = conn.execute(text("SELECT title FROM goals WHERE id = :id"), {"id": goal_id}).first()
    return row[0] if row else ""