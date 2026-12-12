import os
import sqlite3
from app.core.config import USERS_DB_PATH, get_database_url


def init_users_db(db_path: str = USERS_DB_PATH) -> None:
    """Ensure the users and otp_codes tables exist in Neon PostgreSQL or local SQLite."""
    pg_url = get_database_url(db_path)
    users_ddl = """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """
    otp_ddl = """
        CREATE TABLE IF NOT EXISTS otp_codes (
            email TEXT NOT NULL,
            purpose TEXT NOT NULL,
            code_hash TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,
            PRIMARY KEY (email, purpose)
        )
    """
    if pg_url:
        import psycopg

        with psycopg.connect(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(users_ddl)
                cur.execute(otp_ddl)
            conn.commit()
        return

    os.makedirs(os.path.dirname(db_path), exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(users_ddl)
        conn.execute(otp_ddl)
        conn.commit()
