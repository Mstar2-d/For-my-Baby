"""Letter and reply storage.

Uses the Postgres database in the DATABASE_URL environment variable (Neon).
If it isn't set, it uses a local file called letters.db, which is fine for
testing on your own computer but is erased on Render when it redeploys.
"""
import json
import os
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import create_engine, inspect, text

OLD_JSON = Path(__file__).with_name("letters.json")


def _database_url():
    url = os.environ.get("DATABASE_URL", "").strip()
    if not url:
        return "sqlite:///" + str(Path(__file__).with_name("letters.db"))
    # Neon gives "postgres://" or "postgresql://".
    # SQLAlchemy needs to be told to use the psycopg driver.
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


engine = create_engine(_database_url(), pool_pre_ping=True, pool_recycle=300)

SEEN_LIMIT = 1000


def now_stamp():
    """A fixed-width timestamp, so sorting and comparing text timestamps is exact."""
    return datetime.now().isoformat(timespec="microseconds")


def _letter(row):
    """Turns a database row into the dictionary the pages use."""
    return {
        "id": row["id"],
        "to": row["to_name"],
        "sender": row["sender"],
        "body": row["body"],
        "date": row["written"],
        "created": row["created"],
    }


def init_db():
    """Creates the tables the first time, and updates older ones if needed."""
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS letters (
                id TEXT PRIMARY KEY,
                to_name TEXT NOT NULL,
                sender TEXT NOT NULL,
                body TEXT NOT NULL,
                written TEXT NOT NULL,
                created TEXT NOT NULL
            )
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS replies (
                id TEXT PRIMARY KEY,
                letter_id TEXT NOT NULL,
                body TEXT NOT NULL,
                written TEXT NOT NULL,
                created TEXT NOT NULL,
                author TEXT NOT NULL DEFAULT 'Mariah'
            )
        """))
<<<<<<< HEAD
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS site_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """))
=======
        # Replies used to be written only by Mariah, so older ones had no author.
        # They are marked as hers.
        columns = {c["name"] for c in inspect(conn).get_columns("replies")}
        if "author" not in columns:
            conn.execute(text("ALTER TABLE replies ADD COLUMN author TEXT NOT NULL DEFAULT 'Mariah'"))
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940
    _import_old_letters()


def _import_old_letters():
    """One time only: moves letters from an old letters.json into the database."""
    if not OLD_JSON.exists():
        return
    with engine.begin() as conn:
        if conn.execute(text("SELECT COUNT(*) FROM letters")).scalar():
            return
        try:
            old = json.loads(OLD_JSON.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return
        base = datetime.now()
        for i, letter in enumerate(old):   # the old file is newest first
            conn.execute(
                text("""INSERT INTO letters (id, to_name, sender, body, written, created)
                        VALUES (:id, :to, :sender, :body, :date, :created)"""),
                {
                    "id": letter["id"],
                    "to": letter.get("to", ""),
                    "sender": letter.get("sender", ""),
                    "body": letter.get("body", ""),
                    "date": letter.get("date", ""),
                    "created": (base - timedelta(seconds=i)).isoformat(),
                },
            )


# ---------- Letters ----------

def load_letters():
    """All letters, newest first."""
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT * FROM letters ORDER BY created DESC")).mappings().all()
    return [_letter(r) for r in rows]


def get_letter(letter_id):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT * FROM letters WHERE id = :id"), {"id": letter_id}
        ).mappings().first()
    return _letter(row) if row else None


def save_letter(letter):
    """Updates the letter if it exists, otherwise adds it as a new one."""
    params = {
        "id": letter["id"],
        "to": letter["to"],
        "sender": letter["sender"],
        "body": letter["body"],
        "date": letter["date"],
        "created": now_stamp(),
    }
    with engine.begin() as conn:
        updated = conn.execute(
            text("""UPDATE letters
                    SET to_name = :to, sender = :sender, body = :body, written = :date
                    WHERE id = :id"""),
            params,
        ).rowcount
        if not updated:
            conn.execute(
                text("""INSERT INTO letters (id, to_name, sender, body, written, created)
                        VALUES (:id, :to, :sender, :body, :date, :created)"""),
                params,
            )


def delete_letter(letter_id):
    """Deletes the letter and every reply written under it."""
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM replies WHERE letter_id = :id"), {"id": letter_id})
        conn.execute(text("DELETE FROM letters WHERE id = :id"), {"id": letter_id})


# ---------- Replies ----------

def replies_for(letter_id):
    """All replies to one letter, oldest first."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("""SELECT id, body, written, author FROM replies
                    WHERE letter_id = :id ORDER BY created ASC"""),
            {"id": letter_id},
        ).mappings().all()
    return [
        {"id": r["id"], "body": r["body"], "date": r["written"], "author": r["author"]}
        for r in rows
    ]


def reply_counts():
    """How many replies each letter has, like {'a1b2c3': 2}."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("SELECT letter_id, COUNT(*) AS n FROM replies GROUP BY letter_id")
        ).mappings().all()
    return {r["letter_id"]: r["n"] for r in rows}


def add_reply(letter_id, body, written, author):
    with engine.begin() as conn:
        conn.execute(
            text("""INSERT INTO replies (id, letter_id, body, written, created, author)
                    VALUES (:id, :letter_id, :body, :written, :created, :author)"""),
            {
                "id": uuid.uuid4().hex,
                "letter_id": letter_id,
                "body": body,
                "written": written,
<<<<<<< HEAD
                "created": now_stamp(),
=======
                "created": datetime.now().isoformat(),
                "author": author,
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940
            },
        )


def delete_reply(letter_id, reply_id, author):
    """You can only delete your own replies."""
    with engine.begin() as conn:
        conn.execute(
<<<<<<< HEAD
            text("DELETE FROM replies WHERE id = :id AND letter_id = :letter_id"),
            {"id": reply_id, "letter_id": letter_id},
        )


# ---------- Small settings and notification read state ----------

def get_meta(key, default=None):
    with engine.connect() as conn:
        row = conn.execute(
            text("SELECT value FROM site_meta WHERE key = :key"), {"key": key}
        ).first()
    return row[0] if row else default


def set_meta(key, value):
    with engine.begin() as conn:
        updated = conn.execute(
            text("UPDATE site_meta SET value = :value WHERE key = :key"),
            {"key": key, "value": value},
        ).rowcount
        if not updated:
            conn.execute(
                text("INSERT INTO site_meta (key, value) VALUES (:key, :value)"),
                {"key": key, "value": value},
            )


def claim_meta_once(key, value="1"):
    """Atomically records `key` only the first time it is seen.

    Returns True for the single caller that created it, False if it already
    exists (safe even with several gunicorn workers running at once).
    Works on both PostgreSQL and SQLite.
    """
    with engine.begin() as conn:
        result = conn.execute(
            text("INSERT INTO site_meta (key, value) VALUES (:key, :value) "
                 "ON CONFLICT (key) DO NOTHING"),
            {"key": key, "value": value},
        )
        return (result.rowcount or 0) == 1


def all_reply_ids():
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(text("SELECT id FROM replies"))]


def reply_ids_for(letter_id):
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(
            text("SELECT id FROM replies WHERE letter_id = :id"), {"id": letter_id}
        )]


def all_replies(limit=500):
    """Replies on letters that still exist, newest first (used by the notification bell)."""
    with engine.connect() as conn:
        rows = conn.execute(
            text("""SELECT r.id, r.letter_id, r.body, r.written, r.created
                    FROM replies r INNER JOIN letters l ON l.id = r.letter_id
                    ORDER BY r.created DESC LIMIT :n"""),
            {"n": limit},
        ).mappings().all()
    return [
        {
            "id": r["id"],
            "letter_id": r["letter_id"],
            "body": r["body"],
            "date": r["written"],
            "created": r["created"],
        }
        for r in rows
    ]


def get_seen_ids(key, all_current_ids):
    """Ids of letters/replies already read. On first run, everything already saved counts as read."""
    raw = get_meta(key)
    if raw is None:
        initial = list(dict.fromkeys(all_current_ids))[-SEEN_LIMIT:]
        set_meta(key, json.dumps(initial))
        return set(initial)
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            raise ValueError
        return {str(x) for x in data}
    except ValueError:
        return set()


def mark_seen_ids(key, ids_to_add, all_current_ids):
    current = get_seen_ids(key, all_current_ids)
    merged = list(dict.fromkeys(list(current) + [str(i) for i in ids_to_add]))
    set_meta(key, json.dumps(merged[-SEEN_LIMIT:]))
=======
            text("""DELETE FROM replies
                    WHERE id = :id AND letter_id = :letter_id AND author = :author"""),
            {"id": reply_id, "letter_id": letter_id, "author": author},
        )
>>>>>>> 9b12e4830b848d7ad6faaaebb7ca56ae00237940
