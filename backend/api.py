from contextlib import asynccontextmanager
import os
import shutil
import tempfile
from typing import List
from fastapi import Depends, FastAPI, UploadFile, File, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

# Import LangChain / RAG utilities
from auth import (
    authenticate_user,
    create_access_token,
    create_user,
    get_current_user,
    init_users_db,
)
from get_embedding_function import get_embedding_function
from pgvector_store import (
    init_pgvector_store,
    is_postgres_enabled,
    pg_add_chunks,
    pg_delete_document,
    pg_get_stats,
    pg_reset_workspace,
)
from populate_database import (
    ALLOWED_EXTENSIONS,
    add_to_chroma,
    delete_document_chunks,
    load_single_document,
    resolve_safe_data_path,
    split_documents,
)
from query_data import execute_rag_query

# Define absolute paths to ensure robustness across different starting directories
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

# Load environment variables from backend or root
load_dotenv(os.path.join(SCRIPT_DIR, ".env"))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

STORAGE_ROOT = (os.getenv("RENDER_DISK_PATH") or "").strip() or SCRIPT_DIR
CHROMA_PATH = os.path.join(STORAGE_ROOT, "chroma")
DATA_PATH = os.path.join(STORAGE_ROOT, "data")
WORKSPACES_PATH = os.path.join(STORAGE_ROOT, "workspaces")

# Ensure local folders exist when running without Postgres
if not is_postgres_enabled():
    os.makedirs(DATA_PATH, exist_ok=True)
    os.makedirs(CHROMA_PATH, exist_ok=True)
    os.makedirs(WORKSPACES_PATH, exist_ok=True)


def get_allowed_origins() -> List[str]:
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


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize auth storage and vector storage on server startup."""
    init_users_db()
    if is_postgres_enabled():
        init_pgvector_store()
    else:
        sync_data_folder_with_chroma(data_path=DATA_PATH, chroma_path=CHROMA_PATH)
    yield


# Initialize FastAPI app
app = FastAPI(
    title="NovaQuest AI API",
    description="FastAPI Backend for NovaQuest AI - Multilingual RAG Knowledge Engine (Groq Powered)",
    lifespan=lifespan,
)

# Add CORS middleware to support local dev and Render production frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# Pydantic models for request/response bodies
class QueryRequest(BaseModel):
    query: str


class QueryResponse(BaseModel):
    answer: str
    sources: List[dict]


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str


class LoginRequest(BaseModel):
    email: str
    password: str


def get_user_workspace(user: dict) -> tuple[str, str]:
    """Return isolated (data_path, chroma_path) for the authenticated user or guest."""
    if user.get("is_guest"):
        os.makedirs(DATA_PATH, exist_ok=True)
        os.makedirs(CHROMA_PATH, exist_ok=True)
        return DATA_PATH, CHROMA_PATH

    user_root = os.path.join(WORKSPACES_PATH, user["id"])
    user_data_path = os.path.join(user_root, "data")
    user_chroma_path = os.path.join(user_root, "chroma")
    os.makedirs(user_data_path, exist_ok=True)
    os.makedirs(user_chroma_path, exist_ok=True)
    return user_data_path, user_chroma_path


@app.get("/api/health")
async def health_check():
    """Health check endpoint for Render deployment monitoring."""
    return {
        "status": "ok",
        "storage": "postgres" if is_postgres_enabled() else "local",
    }


@app.post("/api/auth/register")
async def register(payload: RegisterRequest):
    """Register a new user account and return a JWT access token."""
    try:
        user = create_user(payload.name, payload.email, payload.password)
    except ValueError as err:
        msg = str(err)
        code = status.HTTP_409_CONFLICT if "already exists" in msg.lower() else status.HTTP_400_BAD_REQUEST
        raise HTTPException(status_code=code, detail=msg)

    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@app.post("/api/auth/login")
async def login(payload: LoginRequest):
    """Authenticate an existing user and return a JWT access token."""
    user = authenticate_user(payload.email, payload.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    token = create_access_token(user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user,
    }


@app.post("/api/auth/guest")
async def guest_login():
    """Issue a temporary guest access token."""
    guest_user = {
        "id": "guest",
        "name": "Guest",
        "email": "",
        "is_guest": True,
    }
    token = create_access_token(guest_user)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": guest_user,
    }


@app.get("/api/auth/me")
async def get_me(current_user: dict = Depends(get_current_user)):
    """Return the currently authenticated user profile."""
    return {"user": current_user}


def sync_data_folder_with_chroma(
    indexed_docs: List[str] | None = None,
    data_path: str = DATA_PATH,
    chroma_path: str = CHROMA_PATH,
) -> bool:
    """Ensure all physical files in `data_path` are indexed into `chroma_path`. Returns True if synced."""
    try:
        if not os.path.exists(data_path):
            os.makedirs(data_path, exist_ok=True)
            return False

        if indexed_docs is None:
            _, indexed_docs = get_db_stats_helper(chroma_path=chroma_path)
        indexed_docs_lower = {d.lower() for d in indexed_docs}

        files_on_disk = [
            f for f in os.listdir(data_path)
            if os.path.isfile(os.path.join(data_path, f))
        ]
        unindexed_files = [
            f for f in files_on_disk
            if f.lower() not in indexed_docs_lower
            and os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
        ]

        if not unindexed_files:
            return False

        print(f"Syncing {len(unindexed_files)} unindexed file(s) from '{data_path}' into ChromaDB...")
        loaded_docs = []
        for filename in unindexed_files:
            file_path = os.path.join(data_path, filename)
            docs = load_single_document(file_path)
            if docs:
                loaded_docs.extend(docs)

        if loaded_docs:
            chunks = split_documents(loaded_docs)
            if chunks:
                add_to_chroma(chunks, chroma_path=chroma_path)
                print("Auto-sync complete!")
                return True
        return False
    except Exception as e:
        print(f"Data sync error: {e}")
        return False


def get_db_stats_helper(chroma_path: str = CHROMA_PATH):
    """Helper to retrieve statistics about the active Chroma index."""
    try:
        if not os.path.exists(chroma_path) or not os.listdir(chroma_path):
            return 0, []

        from langchain_chroma import Chroma

        embedding_function = get_embedding_function()
        db = Chroma(persist_directory=chroma_path, embedding_function=embedding_function)
        db_data = db.get(include=["metadatas"])

        chunk_count = len(db_data["ids"])

        # Extract unique document names from metadata
        sources = set()
        if db_data["metadatas"]:
            for meta in db_data["metadatas"]:
                if meta and "source" in meta:
                    sources.add(meta["source"].replace('\\', '/').split('/')[-1])

        return chunk_count, sorted(list(sources))
    except Exception as e:
        print(f"Error getting DB stats: {e}")
        return 0, []


@app.get("/api/stats")
async def get_stats(current_user: dict = Depends(get_current_user)):
    """Retrieve active database statistics for the current user's workspace."""
    groq_key = os.getenv("GROQ_API_KEY")
    has_api_key = bool(groq_key and groq_key != "your_groq_api_key_here")

    if is_postgres_enabled():
        chunk_count, doc_list = pg_get_stats(current_user["id"])
    else:
        user_data_path, user_chroma_path = get_user_workspace(current_user)
        chunk_count, doc_list = get_db_stats_helper(chroma_path=user_chroma_path)
        if sync_data_folder_with_chroma(indexed_docs=doc_list, data_path=user_data_path, chroma_path=user_chroma_path):
            chunk_count, doc_list = get_db_stats_helper(chroma_path=user_chroma_path)

    return {
        "connected": True,
        "has_api_key": has_api_key,
        "chunk_count": chunk_count,
        "documents": doc_list,
    }


@app.post("/api/upload")
async def upload_files(
    files: List[UploadFile] = File(...),
    current_user: dict = Depends(get_current_user),
):
    """Upload documents and instantly parse, chunk, and index them into the user's vector store."""
    use_postgres = is_postgres_enabled()
    workspace_id = current_user["id"]
    results_details = []
    success_count = 0
    failed_count = 0
    files_to_ingest = []
    temp_dir_ctx = tempfile.TemporaryDirectory() if use_postgres else None

    try:
        target_data_path = temp_dir_ctx.name if use_postgres else get_user_workspace(current_user)[0]
        user_chroma_path = "" if use_postgres else get_user_workspace(current_user)[1]

        for file in files:
            raw_filename = file.filename or ""
            try:
                filename, file_path = resolve_safe_data_path(raw_filename, target_data_path)
            except ValueError as path_err:
                results_details.append({
                    "filename": raw_filename or "unknown",
                    "status": "failed",
                    "error": str(path_err),
                })
                failed_count += 1
                await file.close()
                continue

            ext = os.path.splitext(filename)[1].lower()
            if ext not in ALLOWED_EXTENSIONS:
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": "Unsupported file format. Only PDF, TXT, and MD are allowed.",
                })
                failed_count += 1
                await file.close()
                continue

            # Upsert check: if it exists, delete its old vector chunks
            if use_postgres:
                deleted_chunks = pg_delete_document(filename, workspace_id)
            else:
                deleted_chunks = delete_document_chunks(filename, chroma_path=user_chroma_path)
            status_type = "updated (upserted)" if deleted_chunks > 0 else "inserted"

            # Save the physical file (temp dir for Neon Postgres, workspace data/ for local)
            try:
                with open(file_path, "wb") as f:
                    shutil.copyfileobj(file.file, f)
                files_to_ingest.append((filename, file_path, status_type))
            except Exception as save_err:
                print(f"Error saving file {filename}: {save_err}")
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": "Failed to save uploaded file.",
                })
                failed_count += 1
            finally:
                await file.close()

        # Ingest/Process the files
        for filename, file_path, status_type in files_to_ingest:
            try:
                loaded = load_single_document(file_path)
                if loaded:
                    chunks = split_documents(loaded)
                    if chunks:
                        if use_postgres:
                            pg_add_chunks(chunks, workspace_id)
                        else:
                            add_to_chroma(chunks, chroma_path=user_chroma_path)
                        results_details.append({
                            "filename": filename,
                            "status": status_type,
                            "chunks": len(chunks),
                        })
                        success_count += 1
                    else:
                        results_details.append({
                            "filename": filename,
                            "status": "failed",
                            "error": "Document could not be split into any valid text chunks.",
                        })
                        failed_count += 1
                else:
                    results_details.append({
                        "filename": filename,
                        "status": "failed",
                        "error": "Failed to read document contents. Possible corruption or invalid file format.",
                    })
                    failed_count += 1
            except Exception as process_err:
                print(f"Error processing document {filename}: {process_err}")
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": "Processing error while indexing document.",
                })
                failed_count += 1

        if use_postgres:
            chunk_count, updated_docs = pg_get_stats(workspace_id)
        else:
            chunk_count, updated_docs = get_db_stats_helper(chroma_path=user_chroma_path)

        return {
            "status": "completed",
            "summary": {
                "success_count": success_count,
                "failed_count": failed_count,
            },
            "details": results_details,
            "chunk_count": chunk_count,
            "documents": updated_docs,
        }
    except Exception as e:
        print(f"Bulk ingestion error: {e}")
        raise HTTPException(status_code=500, detail="Internal error during file ingestion.")
    finally:
        if temp_dir_ctx is not None:
            temp_dir_ctx.cleanup()


@app.post("/api/query", response_model=QueryResponse)
async def query_endpoint(
    payload: QueryRequest,
    current_user: dict = Depends(get_current_user),
):
    """Execute hybrid search against the user's vector store and synthesize answers via Groq LLM."""
    query_text = payload.query.strip()
    if not query_text:
        raise HTTPException(status_code=400, detail="Query text cannot be empty.")

    user_chroma_path = "" if is_postgres_enabled() else get_user_workspace(current_user)[1]
    try:
        result = execute_rag_query(
            query_text,
            k=10,
            chroma_path=user_chroma_path,
            workspace_id=current_user["id"],
        )
        return QueryResponse(answer=result["answer"], sources=[])
    except Exception as e:
        print(f"Query execution error: {e}")
        raise HTTPException(status_code=500, detail="Failed to execute retrieval query.")


@app.delete("/api/documents/{filename}")
async def delete_document(
    filename: str,
    current_user: dict = Depends(get_current_user),
):
    """Delete a single document and all its corresponding vector chunks from the user's DB."""
    use_postgres = is_postgres_enabled()
    workspace_id = current_user["id"]

    if use_postgres:
        try:
            safe_filename, _ = resolve_safe_data_path(filename)
        except ValueError as path_err:
            raise HTTPException(status_code=400, detail=str(path_err))

        try:
            deleted_chunks = pg_delete_document(safe_filename, workspace_id)
            if deleted_chunks == 0:
                raise HTTPException(status_code=404, detail=f"Document '{safe_filename}' not found.")
            chunk_count, updated_docs = pg_get_stats(workspace_id)
            return {
                "status": "success",
                "message": f"Successfully deleted '{safe_filename}' from system databases.",
                "chunk_count": chunk_count,
                "documents": updated_docs,
            }
        except HTTPException:
            raise
        except Exception as e:
            print(f"Deletion error: {e}")
            raise HTTPException(status_code=500, detail="Failed to delete document.")

    user_data_path, user_chroma_path = get_user_workspace(current_user)
    try:
        safe_filename, file_path = resolve_safe_data_path(filename, user_data_path)
    except ValueError as path_err:
        raise HTTPException(status_code=400, detail=str(path_err))

    try:
        deleted_chunks = delete_document_chunks(safe_filename, chroma_path=user_chroma_path)
        deleted_file = False
        if os.path.exists(file_path):
            os.remove(file_path)
            deleted_file = True
            print(f"Deleted physical file {file_path}")

        if deleted_chunks == 0 and not deleted_file:
            raise HTTPException(status_code=404, detail=f"Document '{safe_filename}' not found.")

        chunk_count, updated_docs = get_db_stats_helper(chroma_path=user_chroma_path)
        return {
            "status": "success",
            "message": f"Successfully deleted '{safe_filename}' from system databases.",
            "chunk_count": chunk_count,
            "documents": updated_docs,
        }
    except HTTPException:
        raise
    except Exception as e:
        print(f"Deletion error: {e}")
        raise HTTPException(status_code=500, detail="Failed to delete document.")


@app.post("/api/reset")
async def reset_database(current_user: dict = Depends(get_current_user)):
    """Completely wipe the user's vector database and source files."""
    if is_postgres_enabled():
        try:
            pg_reset_workspace(current_user["id"])
            return {
                "status": "success",
                "message": "Vector DB and source repository wiped successfully.",
                "chunk_count": 0,
                "documents": [],
            }
        except Exception as e:
            print(f"Reset error: {e}")
            raise HTTPException(status_code=500, detail="Failed to reset database.")

    user_data_path, user_chroma_path = get_user_workspace(current_user)
    try:
        if os.path.exists(user_chroma_path):
            shutil.rmtree(user_chroma_path)
        if os.path.exists(user_data_path):
            shutil.rmtree(user_data_path)

        os.makedirs(user_data_path, exist_ok=True)
        os.makedirs(user_chroma_path, exist_ok=True)

        return {
            "status": "success",
            "message": "Vector DB and source repository wiped successfully.",
            "chunk_count": 0,
            "documents": [],
        }
    except Exception as e:
        print(f"Reset error: {e}")
        raise HTTPException(status_code=500, detail="Failed to reset database.")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="127.0.0.1", port=8000, reload=True)
