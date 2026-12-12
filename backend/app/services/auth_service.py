from datetime import datetime, timedelta, timezone
import re
import sqlite3
import uuid

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

from app.core.config import (
    GUEST_EXPIRE_HOURS,
    JWT_ALGORITHM,
    TOKEN_EXPIRE_HOURS,
    USERS_DB_PATH,
    get_database_url,
    get_jwt_secret,
)
from app.core.database import init_users_db

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    """Hash a plaintext password with bcrypt."""
    hashed = bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt())
    return hashed.decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against its bcrypt hash."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def validate_registration_fields(name: str, email: str, password: str) -> tuple[str, str]:
    """Validate and normalize name and email, enforcing password length >= 8."""
    clean_name = (name or "").strip()
    clean_email = (email or "").strip().lower()

    if len(clean_name) < 2:
        raise ValueError("Full name must be at least 2 characters.")
    if not EMAIL_REGEX.match(clean_email):
        raise ValueError("Please enter a valid email address.")
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters.")

    return clean_name, clean_email


def create_user(name: str, email: str, password: str, db_path: str = USERS_DB_PATH) -> dict:
    """Create a new registered user or raise ValueError if validation/uniqueness fails."""
    clean_name, clean_email = validate_registration_fields(name, email, password)
    init_users_db(db_path)

    user_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    pw_hash = hash_password(password)
    pg_url = get_database_url(db_path)

    if pg_url:
        import psycopg

        try:
            with psycopg.connect(pg_url) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO users (id, name, email, password_hash, created_at) VALUES (%s, %s, %s, %s, %s)",
                        (user_id, clean_name, clean_email, pw_hash, created_at),
                    )
                conn.commit()
        except psycopg.errors.UniqueViolation as exc:
            raise ValueError("An account with this email already exists.") from exc
    else:
        try:
            with sqlite3.connect(db_path) as conn:
                conn.execute(
                    "INSERT INTO users (id, name, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                    (user_id, clean_name, clean_email, pw_hash, created_at),
                )
                conn.commit()
        except sqlite3.IntegrityError as exc:
            raise ValueError("An account with this email already exists.") from exc

    return {
        "id": user_id,
        "name": clean_name,
        "email": clean_email,
        "is_guest": False,
    }


def authenticate_user(email: str, password: str, db_path: str = USERS_DB_PATH) -> dict | None:
    """Verify credentials against database and return user dict, or None on mismatch."""
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        return None

    init_users_db(db_path)
    pg_url = get_database_url(db_path)

    if pg_url:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(pg_url, row_factory=dict_row) as conn:
            row = conn.execute(
                "SELECT id, name, email, password_hash FROM users WHERE email = %s",
                (clean_email,),
            ).fetchone()
    else:
        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT id, name, email, password_hash FROM users WHERE email = ?",
                (clean_email,),
            ).fetchone()

    if not row or not verify_password(password, row["password_hash"]):
        return None

    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "is_guest": False,
    }


def _lookup_user(column: str, value: str, db_path: str) -> dict | None:
    init_users_db(db_path)
    pg_url = get_database_url(db_path)
    query = f"SELECT id, name, email FROM users WHERE {column} = "

    if pg_url:
        import psycopg
        from psycopg.rows import dict_row

        with psycopg.connect(pg_url, row_factory=dict_row) as conn:
            row = conn.execute(query + "%s", (value,)).fetchone()
    else:
        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(query + "?", (value,)).fetchone()

    if not row:
        return None

    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "is_guest": False,
    }


def get_user_by_id(user_id: str, db_path: str = USERS_DB_PATH) -> dict | None:
    """Lookup a registered user by ID."""
    return _lookup_user("id", user_id, db_path)


def get_user_by_email(email: str, db_path: str = USERS_DB_PATH) -> dict | None:
    """Lookup a registered user by normalized email."""
    clean_email = (email or "").strip().lower()
    return _lookup_user("email", clean_email, db_path) if clean_email else None


def update_user_password(email: str, new_password: str, db_path: str = USERS_DB_PATH) -> None:
    """Update password hash for an existing user."""
    clean_email = (email or "").strip().lower()
    if not new_password or len(new_password) < 8:
        raise ValueError("Password must be at least 8 characters.")

    init_users_db(db_path)
    pw_hash = hash_password(new_password)
    pg_url = get_database_url(db_path)

    if pg_url:
        import psycopg

        with psycopg.connect(pg_url) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE users SET password_hash = %s WHERE email = %s",
                    (pw_hash, clean_email),
                )
            conn.commit()
    else:
        with sqlite3.connect(db_path) as conn:
            conn.execute(
                "UPDATE users SET password_hash = ? WHERE email = ?",
                (pw_hash, clean_email),
            )
            conn.commit()


def create_access_token(user: dict, expires_hours: int | None = None) -> str:
    """Sign a JWT access token for a registered or guest user."""
    is_guest = bool(user.get("is_guest", False))
    ttl_hours = expires_hours if expires_hours is not None else (GUEST_EXPIRE_HOURS if is_guest else TOKEN_EXPIRE_HOURS)
    now = datetime.now(timezone.utc)
    payload = {
        "sub": user["id"],
        "name": user["name"],
        "email": user.get("email", ""),
        "is_guest": is_guest,
        "iat": now,
        "exp": now + timedelta(hours=ttl_hours),
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token."""
    return jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
) -> dict:
    """FastAPI dependency returning the authenticated user or raising 401."""
    if not credentials or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )

    try:
        payload = decode_access_token(credentials.credentials)
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc

    user_id = payload.get("sub")
    if not user_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        )

    if payload.get("is_guest"):
        return {
            "id": "guest",
            "name": "Guest",
            "email": "",
            "is_guest": True,
        }

    user = get_user_by_id(user_id)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account not found. Please sign in again.",
        )
    return user
