
import os
import sqlite3

from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DATABASE_URL = os.environ.get("DATABASE_URL")

if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is missing from .env")

if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgres://", "postgresql+psycopg://", 1
    )
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace(
        "postgresql://", "postgresql+psycopg://", 1
    )

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SQLITE_PATH = os.path.join(BASE_DIR, "database", "memories.db")

if not os.path.exists(SQLITE_PATH):
    raise FileNotFoundError("Local SQLite database was not found.")

# Read the original local database.
source = sqlite3.connect(SQLITE_PATH)
source.row_factory = sqlite3.Row

rows = source.execute(
    "SELECT id, created_at, envelope FROM submissions ORDER BY id"
).fetchall()

# Connect to Neon.
engine = create_engine(DATABASE_URL, pool_pre_ping=True)

try:
    with engine.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS submissions (
                id BIGSERIAL PRIMARY KEY,
                created_at TEXT NOT NULL,
                envelope TEXT NOT NULL
            )
        """))

        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS request_limits (
                scope TEXT NOT NULL,
                client_hash TEXT NOT NULL,
                occurred_at BIGINT NOT NULL
            )
        """))

        conn.execute(text("""
            CREATE INDEX IF NOT EXISTS idx_request_limits_lookup
            ON request_limits(scope, client_hash, occurred_at)
        """))

        for row in rows:
            conn.execute(
                text("""
                    INSERT INTO submissions (id, created_at, envelope)
                    VALUES (:id, :created_at, :envelope)
                    ON CONFLICT (id) DO NOTHING
                """),
                {
                    "id": row["id"],
                    "created_at": row["created_at"],
                    "envelope": row["envelope"],
                },
            )

        # Keep PostgreSQL's auto-generated IDs after migrated IDs.
        conn.execute(text("""
            SELECT setval(
                pg_get_serial_sequence('submissions', 'id'),
                COALESCE((SELECT MAX(id) FROM submissions), 1),
                EXISTS(SELECT 1 FROM submissions)
            )
        """))

    print(f"Migration completed. Local submissions found: {len(rows)}")

    with engine.connect() as conn:
        total = conn.execute(
            text("SELECT COUNT(*) FROM submissions")
        ).scalar_one()

    print(f"Total submissions now in Neon: {total}")

finally:
    source.close()
    engine.dispose()
