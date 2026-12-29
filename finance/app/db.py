"""SQLite connection, schema and migrations. Amounts are integers in minor units (cents)."""
import os
import sqlite3
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))

CATEGORIES = [
    ("groceries", "Groceries", "🛒"), ("restaurants", "Restaurants", "🍽️"), ("drinks", "Coffee and drinks", "☕"),
    ("rent", "Rent and mortgage", "🏠"), ("bills", "Bills", "💡"), ("household", "Household", "🧹"),
    ("transport", "Transport", "🚇"), ("car", "Car and fuel", "⛽"), ("travel", "Travel", "✈️"),
    ("stay", "Accommodation", "🛏️"), ("health", "Health", "💊"), ("sport", "Sport", "🏋️"),
    ("fun", "Entertainment", "🎬"), ("subscriptions", "Subscriptions", "🔁"), ("shopping", "Shopping", "🛍️"),
    ("pets", "Pets", "🐾"), ("gifts", "Gifts", "🎁"), ("education", "Education", "📚"), ("fees", "Taxes and fees", "🧾"),
    ("salary", "Salary", "💼"), ("other", "Other", "💶"),
]

# (version, sql). Additive only: new tables, columns with defaults, indexes. Never rewrite or drop data.
MIGRATIONS: list[tuple[int, str]] = [
    (1, """
    CREATE TABLE categories (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, emoji TEXT NOT NULL, position INTEGER NOT NULL DEFAULT 0,
        hidden INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE groups (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, emoji TEXT NOT NULL DEFAULT '👥',
        kind TEXT NOT NULL DEFAULT 'group', currency TEXT NOT NULL DEFAULT 'EUR',
        default_split TEXT, simplify INTEGER NOT NULL DEFAULT 1, archived_at TEXT, created_by TEXT, created_at TEXT NOT NULL
    );
    CREATE TABLE members (
        id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
        name TEXT NOT NULL, user TEXT, pay_info TEXT NOT NULL DEFAULT '', active INTEGER NOT NULL DEFAULT 1,
        position INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE expenses (
        id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
        key TEXT UNIQUE, kind TEXT NOT NULL DEFAULT 'expense', title TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
        category TEXT NOT NULL DEFAULT 'other', day TEXT NOT NULL,
        amount INTEGER NOT NULL, currency TEXT NOT NULL, rate TEXT NOT NULL DEFAULT '1', base_amount INTEGER NOT NULL,
        base_typed INTEGER NOT NULL DEFAULT 0, paid TEXT NOT NULL, split TEXT NOT NULL, recurring_id INTEGER,
        created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT
    );
    CREATE INDEX expenses_group_day ON expenses(group_id, day);
    CREATE TABLE entries (
        expense_id INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
        member_id INTEGER NOT NULL REFERENCES members(id),
        paid INTEGER NOT NULL DEFAULT 0, owed INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (expense_id, member_id)
    );
    CREATE INDEX entries_member ON entries(member_id);
    CREATE TABLE split_presets (
        id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
        name TEXT NOT NULL, split TEXT NOT NULL
    );
    CREATE TABLE recurring (
        id INTEGER PRIMARY KEY, group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
        template TEXT NOT NULL, unit TEXT NOT NULL, every INTEGER NOT NULL DEFAULT 1,
        start_day TEXT NOT NULL, next_day TEXT NOT NULL, end_day TEXT, active INTEGER NOT NULL DEFAULT 1, created_by TEXT
    );
    CREATE TABLE receipts (
        id INTEGER PRIMARY KEY, expense_id INTEGER NOT NULL REFERENCES expenses(id) ON DELETE CASCADE,
        file TEXT NOT NULL, mime TEXT NOT NULL, bytes INTEGER NOT NULL, created_at TEXT NOT NULL
    );
    CREATE TABLE fx_rates (
        day TEXT NOT NULL, base TEXT NOT NULL, quote TEXT NOT NULL, rate TEXT NOT NULL, rate_day TEXT NOT NULL,
        PRIMARY KEY (day, base, quote)
    );
    CREATE TABLE events (
        id INTEGER PRIMARY KEY, at TEXT NOT NULL, user TEXT, group_id INTEGER NOT NULL REFERENCES groups(id) ON DELETE CASCADE,
        expense_id INTEGER, action TEXT NOT NULL, title TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '',
        before TEXT, undone INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX events_group ON events(group_id, id);
    CREATE TABLE user_settings (user TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (user, key))
    """),
    (2, """
    ALTER TABLE recurring ADD COLUMN key TEXT;
    ALTER TABLE recurring ADD COLUMN prev_amount INTEGER;
    ALTER TABLE recurring ADD COLUMN price_day TEXT;
    ALTER TABLE recurring ADD COLUMN deleted_at TEXT;
    CREATE UNIQUE INDEX recurring_key ON recurring(key);
    CREATE INDEX expenses_recurring ON expenses(recurring_id)
    """),
]


def migrate(conn: sqlite3.Connection) -> int:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for version, sql in MIGRATIONS:
        if version > current:
            conn.execute("BEGIN")
            try:
                for stmt in sql.split(";"):
                    if stmt.strip():
                        conn.execute(stmt)
                conn.execute(f"PRAGMA user_version = {int(version)}")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
            current = version
    return current


def connect(path: Path | None = None) -> sqlite3.Connection:
    path = path or DATA_DIR / "finance.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    migrate(conn)
    conn.executemany("INSERT OR IGNORE INTO categories(id, name, emoji, position) VALUES (?,?,?,?)",
                     [(*c, i) for i, c in enumerate(CATEGORIES)])
    return conn
