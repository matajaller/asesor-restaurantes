import sqlite3
from pathlib import Path

# Database file sits next to this module, same anchoring idea as REPO_ROOT in the notebook
API_DIR = Path(__file__).resolve().parent
DB_PATH = API_DIR / "restaurant.db"
SCHEMA_PATH = API_DIR / "schema.sql"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row            # rows behave like dicts: row["name"]
    conn.execute("PRAGMA foreign_keys = ON")  # SQLite ignores foreign keys unless asked
    return conn


def init_db():
    # Safe to run repeatedly: every CREATE uses IF NOT EXISTS
    conn = get_connection()
    try:
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
    print(f"Database ready at {DB_PATH}")