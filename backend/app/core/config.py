import os
import secrets
from dotenv import load_dotenv

# Resolve backend/ and project root directories regardless of working directory
CORE_DIR = os.path.dirname(os.path.abspath(__file__))
APP_DIR = os.path.dirname(CORE_DIR)
BACKEND_DIR = os.path.dirname(APP_DIR)
PROJECT_ROOT = os.path.dirname(BACKEND_DIR)

load_dotenv(os.path.join(BACKEND_DIR, ".env"))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

STORAGE_ROOT = (os.getenv("RENDER_DISK_PATH") or "").strip() or BACKEND_DIR
CHROMA_PATH = os.path.join(STORAGE_ROOT, "chroma")
DATA_PATH = os.path.join(STORAGE_ROOT, "data")
WORKSPACES_PATH = os.path.join(STORAGE_ROOT, "workspaces")
USERS_DB_PATH = os.path.join(STORAGE_ROOT, "users.db")
JWT_SECRET_FILE = os.path.join(STORAGE_ROOT, ".jwt_secret")

JWT_ALGORITHM = "HS256"
TOKEN_EXPIRE_HOURS = 24 * 7
GUEST_EXPIRE_HOURS = 24
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}
MAX_DISTANCE = 1.75
GROQ_MODEL_NAME = "openai/gpt-oss-20b"


def get_database_url(db_path_override: str | None = None) -> str:
    """Return normalized PostgreSQL URL unless an explicit local SQLite path override was passed."""
    if db_path_override is not None and db_path_override != USERS_DB_PATH:
        return ""
    url = (os.getenv("DATABASE_URL") or "").strip().strip("'\"")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url and "?" not in url and "sslmode=" in url:
        url = url.replace("sslmode=", "?sslmode=", 1)
    return url


def is_postgres_enabled() -> bool:
    """Return True when PostgreSQL DATABASE_URL is configured."""
    return bool(get_database_url())


def get_jwt_secret() -> str:
    """Return JWT signing secret from env or persistent local secret file."""
    env_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret

    if os.path.exists(JWT_SECRET_FILE):
        with open(JWT_SECRET_FILE, "r", encoding="utf-8") as f:
            stored = f.read().strip()
            if stored:
                return stored

    os.makedirs(os.path.dirname(JWT_SECRET_FILE), exist_ok=True)
    generated = secrets.token_hex(32)
    with open(JWT_SECRET_FILE, "w", encoding="utf-8") as f:
        f.write(generated)
    return generated


def get_allowed_origins() -> list[str]:
    """Build CORS origin allowlist for local dev and deployed frontend URLs."""
    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]
    frontend_url = (os.getenv("FRONTEND_URL") or "").strip().rstrip("/")
    if frontend_url and frontend_url not in origins:
        origins.append(frontend_url)

    extra_origins = (os.getenv("ALLOWED_ORIGINS") or "").strip()
    if extra_origins:
        for origin in extra_origins.split(","):
            cleaned = origin.strip().rstrip("/")
            if cleaned and cleaned not in origins:
                origins.append(cleaned)
    return origins


def configure_langsmith() -> bool:
    """Enable LangSmith tracing automatically when LANGSMITH_API_KEY (or LANGCHAIN_API_KEY) is set."""
    api_key = (os.getenv("LANGSMITH_API_KEY") or os.getenv("LANGCHAIN_API_KEY") or "").strip()
    if not api_key:
        return False

    explicit_tracing = (
        os.getenv("LANGSMITH_TRACING") or os.getenv("LANGCHAIN_TRACING_V2") or ""
    ).strip().lower()
    if explicit_tracing == "false":
        return False

    os.environ.setdefault("LANGSMITH_TRACING", "true")
    os.environ.setdefault("LANGCHAIN_TRACING_V2", "true")
    os.environ.setdefault("LANGSMITH_API_KEY", api_key)
    os.environ.setdefault("LANGCHAIN_API_KEY", api_key)
    project_name = (os.getenv("LANGSMITH_PROJECT") or os.getenv("LANGCHAIN_PROJECT") or "").strip() or "NovaQuest-AI"
    os.environ.setdefault("LANGSMITH_PROJECT", project_name)
    os.environ.setdefault("LANGCHAIN_PROJECT", project_name)
    return True
