"""Shared helpers: database access, people and who is calling, access to spaces, settings, history. No routes."""
import contextlib
import json
import os
import threading
import unicodedata
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, Query, Request

from . import db

HOME = "EUR"  # currency of the personal overview
STATIC = Path(__file__).parent / "static"
API_VERSION = "1.1.0"  # bump on API changes (minor: additive, major: breaking); independent of the add-on version
VERSION = os.environ.get("FIN_VERSION", "dev")
INGRESS_IP = "172.30.32.2"  # the Supervisor's ingress proxy
_conn = None
_lock = threading.RLock()


def conn():
    global _conn
    if _conn is None:
        _conn = db.connect()
        seed_spaces()
    return _conn


def q(sql, args=()):
    with _lock:
        return [dict(r) for r in conn().execute(sql, args).fetchall()]


def q1(sql, args=()):
    rows = q(sql, args)
    return rows[0] if rows else None


def ex(sql, args=()):
    with _lock:
        return conn().execute(sql, args).lastrowid


_depth = 0


@contextlib.contextmanager
def tx():
    """All writes inside happen or none do. Nested use joins the outer transaction."""
    global _depth
    with _lock:
        c = conn()
        if _depth == 0:
            c.execute("BEGIN IMMEDIATE")
        _depth += 1
        try:
            yield
        except BaseException:
            _depth -= 1
            if _depth == 0:
                c.execute("ROLLBACK")
            raise
        _depth -= 1
        if _depth == 0:
            c.execute("COMMIT")


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def local_today():
    """Today in the Pi's local time zone (the Supervisor sets TZ)."""
    return datetime.now(UTC).astimezone().date()


def norm(text):
    """Lowercase, accents removed: 'Água' and 'agua' match."""
    return "".join(c for c in unicodedata.normalize("NFKD", (text or "").lower()) if not unicodedata.combining(c))


# ---------- add-on options and people ----------
def option(name, env, default):
    """An add-on option (/data/options.json), or its environment variable in development and tests."""
    raw = os.environ.get(env)
    if raw is not None:
        return [x.strip() for x in raw.split(",") if x.strip()] if isinstance(default, list) else raw
    opts = db.DATA_DIR / "options.json"
    if opts.exists():
        return json.loads(opts.read_text()).get(name, default)
    return default


def users():
    return option("users", "FIN_USERS", []) or people_with_data() or ["Alex", "Sam"]


def people_with_data():
    """Used without the `users` option: the people already in the database, so nobody loses their spaces."""
    return [r["user"] for r in q("SELECT user FROM members WHERE user IS NOT NULL GROUP BY user ORDER BY MIN(id)")]


def lan_access():
    return str(option("lan_access", "FIN_LAN_ACCESS", False)).lower() == "true"


def identity(request: Request):
    """Who is calling, when the network can prove it; None when it cannot.

    Tailscale's HTTPS proxy (runs in this container, so it connects from localhost) and Home Assistant ingress both
    add the logged-in person. The headers are believed only from those two addresses: anyone else could type them.
    """
    peer = request.client.host if request.client else ""
    if peer in ("127.0.0.1", "::1"):
        login = (request.headers.get("Tailscale-User-Login") or "").lower()
        for entry in option("logins", "FIN_LOGINS", []) if login else []:
            name, _, mail = entry.partition("=")
            if mail.strip().lower() == login:
                return next((u for u in users() if u.lower() == name.strip().lower()), None)
    if peer == INGRESS_IP:
        who = " ".join(request.headers.get(h) or "" for h in ("X-Remote-User-Name", "X-Remote-User-Display-Name")).lower()
        return next((u for u in users() if who.strip() and u.lower() in who), None)
    return None


def viewer(request: Request, user: str = Query(description="Person using the app (one of `users`)")):
    """The person a request acts for. A proven identity always wins, so nobody can act as somebody else."""
    known = identity(request)
    if known:
        return known
    if user not in users():
        raise HTTPException(400, f"Unknown user {user!r}")
    return user


def setting(user, key, default=None):
    r = q1("SELECT value FROM user_settings WHERE user = ? AND key = ?", (user, key))
    return r["value"] if r else default


def put_setting(user, key, value):
    ex("""INSERT INTO user_settings(user, key, value) VALUES (?, ?, ?)
          ON CONFLICT(user, key) DO UPDATE SET value = excluded.value""", (user, key, str(value)))


# ---------- spaces ----------
def seed_spaces():
    """First start: a shared space when there are exactly two people. Every start: a personal space for whoever has
    none, so somebody added to the options later gets one too."""
    people = users()
    first = not q1("SELECT 1 AS x FROM groups LIMIT 1")
    with tx():
        if first and len(people) == 2:
            gid = ex("INSERT INTO groups(name, emoji, kind, created_at) VALUES ('Us', '💛', 'couple', ?)", (now(),))
            for i, u in enumerate(people):
                ex("INSERT INTO members(group_id, name, user, position) VALUES (?,?,?,?)", (gid, u, u, i))
        for u in people:
            personal_space(u)


def personal_space(user):
    r = q1("""SELECT g.id FROM groups g JOIN members m ON m.group_id = g.id
              WHERE g.kind = 'personal' AND m.user = ?""", (user,))
    if r:
        return r["id"]
    with tx():
        gid = ex("INSERT INTO groups(name, emoji, kind, created_by, created_at) VALUES ('Personal', '👤', 'personal', ?, ?)",
                 (user, now()))
        ex("INSERT INTO members(group_id, name, user) VALUES (?,?,?)", (gid, user, user))
    return gid


def space(gid, user):
    """The group row with its members, only for a person who is in it. Anyone else gets the same 404 as for a
    group that does not exist."""
    g = q1("SELECT * FROM groups WHERE id = ?", (gid,))
    ms = q("SELECT id, name, user, pay_info, active, position FROM members WHERE group_id = ? ORDER BY position, id", (gid,))
    if not g or not any(m["user"] == user and m["active"] for m in ms):
        raise HTTPException(404, "Not found")
    g["members"] = [{**m, "active": bool(m["active"])} for m in ms]
    g["me"] = next(m["id"] for m in ms if m["user"] == user and m["active"])
    g["simplify"] = bool(g["simplify"])
    g["default_split"] = json.loads(g["default_split"]) if g["default_split"] else None
    return g


def my_group_ids(user):
    return [r["group_id"] for r in q("SELECT DISTINCT group_id FROM members WHERE user = ? AND active = 1", (user,))]


def record(user, gid, action, title, detail="", expense_id=None, before=None):
    """One line of history. `before` is what undo puts back."""
    return ex("""INSERT INTO events(at, user, group_id, expense_id, action, title, detail, before) VALUES (?,?,?,?,?,?,?,?)""",
              (now(), user, gid, expense_id, action, title, detail, json.dumps(before) if before else None))
