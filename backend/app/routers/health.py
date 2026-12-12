from fastapi import APIRouter

from app.core.config import configure_langsmith, is_postgres_enabled

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health_check():
    """Health check endpoint for Render deployment monitoring."""
    return {
        "status": "ok",
        "storage": "postgres" if is_postgres_enabled() else "local",
        "langsmith_enabled": configure_langsmith(),
    }
