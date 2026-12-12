from datetime import datetime, timedelta, timezone
import hmac
import secrets
import sqlite3

from app.core.config import USERS_DB_PATH, get_database_url, get_jwt_secret
from app.core.database import init_users_db
from app.services.auth_service import EMAIL_REGEX


def _hash_otp(email: str, purpose: str, code: str) -> str:
    secret = get_jwt_secret().encode("utf-8")
    msg = f"{email}:{purpose}:{code}".encode("utf-8")
    return hmac.new(secret, msg, "sha256").hexdigest()


def generate_and_store_otp(
    email: str,
    purpose: str = "register",
    db_path: str = USERS_DB_PATH,
    ttl_minutes: int = 10,
) -> str:
    """Generate a 6-digit OTP, store its HMAC hash with expiry, and return the plaintext code."""
    clean_email = (email or "").strip().lower()
    if not EMAIL_REGEX.match(clean_email):
        raise ValueError("Please enter a valid email address.")

    init_users_db(db_path)
    otp_code = f"{secrets.randbelow(1000000):06d}"
    code_hash = _hash_otp(clean_email, purpose, otp_code)
    expires_at = (datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)).isoformat()
    pg_url = get_database_url(db_path)

    if pg_url:
        import psycopg

        with psycopg.connect(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO otp_codes (email, purpose, code_hash, expires_at, attempts)
                    VALUES (%s, %s, %s, %s, 0)
                    ON CONFLICT (email, purpose) DO UPDATE SET
                        code_hash = EXCLUDED.code_hash,
                        expires_at = EXCLUDED.expires_at,
                        attempts = 0
                    """,
                    (clean_email, purpose, code_hash, expires_at),
                )
            conn.commit()
    else:
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                """
                INSERT INTO otp_codes (email, purpose, code_hash, expires_at, attempts)
                VALUES (?, ?, ?, ?, 0)
                ON CONFLICT (email, purpose) DO UPDATE SET
                    code_hash = excluded.code_hash,
                    expires_at = excluded.expires_at,
                    attempts = 0
                """,
                (clean_email, purpose, code_hash, expires_at),
            )
            conn.commit()

    return otp_code


def verify_otp(
    email: str,
    purpose: str,
    code: str,
    db_path: str = USERS_DB_PATH,
    consume: bool = True,
) -> bool:
    """Verify a 6-digit OTP; enforces expiry and max 5 failed attempts."""
    clean_email = (email or "").strip().lower()
    clean_code = (code or "").strip()
    if not clean_email or not clean_code:
        return False

    init_users_db(db_path)
    pg_url = get_database_url(db_path)

    if pg_url:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(pg_url, row_factory=dict_row) as conn:
            row = conn.execute(
                "SELECT code_hash, expires_at, attempts FROM otp_codes WHERE email = %s AND purpose = %s",
                (clean_email, purpose),
            ).fetchone()
    else:
        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT code_hash, expires_at, attempts FROM otp_codes WHERE email = ? AND purpose = ?",
                (clean_email, purpose),
            ).fetchone()

    if not row:
        return False

    if int(row["attempts"] or 0) >= 5:
        raise ValueError("Too many invalid OTP attempts. Please request a new code.")

    expires_at = datetime.fromisoformat(row["expires_at"])
    if datetime.now(timezone.utc) > expires_at:
        return False

    expected_hash = _hash_otp(clean_email, purpose, clean_code)
    if not hmac.compare_digest(row["code_hash"], expected_hash):
        if pg_url:
            import psycopg

            with psycopg.connect(pg_url) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "UPDATE otp_codes SET attempts = attempts + 1 WHERE email = %s AND purpose = %s",
                        (clean_email, purpose),
                    )
                conn.commit()
        else:
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "UPDATE otp_codes SET attempts = attempts + 1 WHERE email = ? AND purpose = ?",
                    (clean_email, purpose),
                )
                conn.commit()
        return False

    if consume:
        if pg_url:
            import psycopg

            with psycopg.connect(pg_url) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "DELETE FROM otp_codes WHERE email = %s AND purpose = %s",
                        (clean_email, purpose),
                    )
                conn.commit()
        else:
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "DELETE FROM otp_codes WHERE email = ? AND purpose = ?",
                    (clean_email, purpose),
                )
                conn.commit()

    return True
