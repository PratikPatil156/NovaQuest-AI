import importlib.util

from fastapi import APIRouter

from app.core.config import configure_langsmith, is_postgres_enabled
from app.rag.embeddings import get_active_embedding_provider

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health_check():
    """Health check endpoint for Render deployment monitoring."""
    return {
        "status": "ok",
        "storage": "postgres" if is_postgres_enabled() else "local",
        "embedding_provider": get_active_embedding_provider(),
        "pdf_engine": "pypdfium2" if importlib.util.find_spec("pypdfium2") else "pypdf",
        "langsmith_enabled": configure_langsmith(),
    }
