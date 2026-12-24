"""Run by the Supervisor before every Home Assistant backup (config.yaml: backup_pre).

SQLite in WAL mode keeps recent writes in finance.db-wal. Copying finance.db and the WAL file at different moments can
produce a broken restore, so: checkpoint the WAL into finance.db, then write finance-snapshot.db with SQLite's online
backup API (a consistent copy even if someone adds an expense meanwhile). WAL/SHM files are excluded from the backup.
Restore: if finance.db is damaged after a restore, stop the add-on and replace it with finance-snapshot.db.
"""
import sqlite3
import sys

from .db import DATA_DIR


def main() -> int:
    src_path = DATA_DIR / "finance.db"
    if not src_path.exists():
        print("finance backup: no database yet")
        return 0
    src = sqlite3.connect(src_path, timeout=30)
    src.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    tmp = DATA_DIR / "finance-snapshot.db.tmp"
    dst = sqlite3.connect(tmp)
    src.backup(dst)
    dst.close()
    src.close()
    tmp.replace(DATA_DIR / "finance-snapshot.db")
    print("finance backup: snapshot written")
    return 0


if __name__ == "__main__":
    sys.exit(main())
