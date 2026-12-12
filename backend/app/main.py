from contextlib import asynccontextmanager
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import (
    CHROMA_PATH,
    DATA_PATH,
    WORKSPACES_PATH,
    configure_langsmith,
    get_allowed_origins,
    is_postgres_enabled,
)
from app.core.database import init_users_db
from app.rag.pgvector_store import init_pgvector_store
from app.routers import auth, documents, health
from app.routers.documents import sync_data_folder_with_chroma


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize auth storage, vector storage, and LangSmith tracing on server startup."""
    configure_langsmith()
    init_users_db()
    if is_postgres_enabled():
        init_pgvector_store()
    else:
        os.makedirs(DATA_PATH, exist_ok=True)
        os.makedirs(CHROMA_PATH, exist_ok=True)
        os.makedirs(WORKSPACES_PATH, exist_ok=True)
        sync_data_folder_with_chroma(data_path=DATA_PATH, chroma_path=CHROMA_PATH)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    application = FastAPI(
        title="NovaQuest AI API",
        description="FastAPI Backend for NovaQuest AI - Multilingual RAG Knowledge Engine (Groq Powered)",
        lifespan=lifespan,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=get_allowed_origins(),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    application.include_router(health.router)
    application.include_router(auth.router)
    application.include_router(documents.router)
    return application


app = create_app()
