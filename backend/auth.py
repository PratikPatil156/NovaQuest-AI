from datetime import datetime, timedelta, timezone
import os
import re
import secrets
import sqlite3
import uuid

import bcrypt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_DB_PATH = os.path.join(SCRIPT_DIR, "users.db")
JWT_SECRET_FILE = os.path.join(SCRIPT_DIR, ".jwt_secret")
JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 24 * 7
GUEST_EXPIRE_HOURS = 24

_EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_bearer_scheme = HTTPBearer(auto_error=False)


def get_jwt_secret() -> str:
    """Return JWT signing secret from environment or persistent local secret file."""
    env_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret

    if os.path.exists(JWT_SECRET_FILE):
        with open(JWT_SECRET_FILE, "r", encoding="utf-8") as f:
            stored = f.read().strip()
            if stored:
                return stored

    generated = secrets.token_hex(32)
    with open(JWT_SECRET_FILE, "w", encoding="utf-8") as f:
        f.write(generated)
    return generated


def init_users_db(db_path: str = USERS_DB_PATH) -> None:
    """Ensure the SQLite users table exists."""
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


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
    if not _EMAIL_REGEX.match(clean_email):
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
    """Verify credentials against SQLite and return user dict, or None on mismatch."""
    clean_email = (email or "").strip().lower()
    if not clean_email or not password:
        return None

    init_users_db(db_path)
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


def get_user_by_id(user_id: str, db_path: str = USERS_DB_PATH) -> dict | None:
    """Lookup a registered user by ID."""
    init_users_db(db_path)
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT id, name, email FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()

    if not row:
        return None

    return {
        "id": row["id"],
        "name": row["name"],
        "email": row["email"],
        "is_guest": False,
    }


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
