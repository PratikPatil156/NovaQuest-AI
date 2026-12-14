import json
import os
import shutil
import tempfile
import time
from typing import List

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from app.core.config import (
    ALLOWED_EXTENSIONS,
    CHROMA_PATH,
    DATA_PATH,
    WORKSPACES_PATH,
    is_postgres_enabled,
)
from app.rag.embeddings import get_embedding_function
from app.rag.ingestion import (
    add_to_chroma,
    delete_document_chunks,
    load_single_document,
    resolve_safe_data_path,
    split_documents,
)
from app.rag.pgvector_store import (
    pg_delete_document_and_get_stats,
    pg_get_stats,
    pg_replace_document_chunks,
    pg_reset_workspace,
)
from app.rag.retriever import execute_rag_query, stream_rag_query
from app.schemas.rag import QueryRequest, QueryResponse
from app.services.auth_service import get_current_user

router = APIRouter(prefix="/api", tags=["documents"])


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


def get_db_stats_helper(chroma_path: str = CHROMA_PATH) -> tuple[int, list[str]]:
    """Retrieve chunk count and indexed filenames from a ChromaDB directory."""
    try:
        if not os.path.exists(chroma_path) or not os.listdir(chroma_path):
            return 0, []

        from langchain_chroma import Chroma

        db = Chroma(persist_directory=chroma_path, embedding_function=get_embedding_function())
        db_data = db.get(include=["metadatas"])
        chunk_count = len(db_data["ids"])

        sources = set()
        if db_data["metadatas"]:
            for meta in db_data["metadatas"]:
                if meta and "source" in meta:
                    sources.add(meta["source"].replace("\\", "/").split("/")[-1])

        return chunk_count, sorted(sources)
    except Exception as e:
        print(f"Error getting DB stats: {e}")
        return 0, []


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

        unindexed_files = [
            f for f in os.listdir(data_path)
            if os.path.isfile(os.path.join(data_path, f))
            and f.lower() not in indexed_docs_lower
            and os.path.splitext(f)[1].lower() in ALLOWED_EXTENSIONS
        ]
        if not unindexed_files:
            return False

        loaded_docs = []
        for filename in unindexed_files:
            docs = load_single_document(os.path.join(data_path, filename))
            if docs:
                loaded_docs.extend(docs)

        if loaded_docs:
            chunks = split_documents(loaded_docs)
            if chunks:
                add_to_chroma(chunks, chroma_path=chroma_path)
                return True
        return False
    except Exception as e:
        print(f"Data sync error: {e}")
        return False


@router.get("/stats")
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


def _save_upload_sync(upload_file: UploadFile, file_path: str) -> None:
    with open(file_path, "wb") as f:
        shutil.copyfileobj(upload_file.file, f)


def _ingest_saved_file_sync(
    filename: str,
    file_path: str,
    use_postgres: bool,
    workspace_id: str,
    user_chroma_path: str,
) -> dict:
    t0 = time.monotonic()
    loaded = load_single_document(file_path)
    t_load = time.monotonic() - t0
    if not loaded:
        return {
            "status": "failed",
            "detail": {
                "filename": filename,
                "status": "failed",
                "error": "Failed to read document contents. Possible corruption or invalid file format.",
            },
        }

    chunks = split_documents(loaded)
    t_split = time.monotonic() - t0 - t_load
    if not chunks:
        return {
            "status": "failed",
            "detail": {
                "filename": filename,
                "status": "failed",
                "error": "Document could not be split into any valid text chunks.",
            },
        }

    t_idx_start = time.monotonic()
    if use_postgres:
        was_updated = pg_replace_document_chunks(filename, chunks, workspace_id)
    else:
        was_updated = delete_document_chunks(filename, chroma_path=user_chroma_path) > 0
        add_to_chroma(chunks, chroma_path=user_chroma_path)
    t_idx = time.monotonic() - t_idx_start
    print(
        f"[upload] {filename}: pages={len(loaded)} chunks={len(chunks)} "
        f"load={t_load:.2f}s split={t_split:.2f}s index={t_idx:.2f}s"
    )

    return {
        "status": "success",
        "detail": {
            "filename": filename,
            "status": "updated (upserted)" if was_updated else "inserted",
            "chunks": len(chunks),
        },
    }


def _format_ingestion_error(process_err: Exception) -> str:
    err_text = str(process_err)
    if "429" in err_text or "RESOURCE_EXHAUSTED" in err_text:
        return "Embedding API rate limit (429) reached. Wait a few seconds and try again."
    if "402" in err_text or "Payment Required" in err_text:
        return (
            "Embedding provider returned 402 Payment Required. "
            "Configure free GEMINI_API_KEY in backend environment variables."
        )
    if "401" in err_text or "403" in err_text or "API_KEY_INVALID" in err_text:
        return "Embedding API key is invalid or unauthorized. Check GEMINI_API_KEY."
    if "timed out" in err_text.lower() or "timeout" in err_text.lower():
        return "Embedding or database request timed out. Please try again."
    if "GEMINI_API_KEY" in err_text:
        return err_text
    return "Processing error while indexing document."


@router.post("/upload")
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
                results_details.append({"filename": raw_filename or "unknown", "status": "failed", "error": str(path_err)})
                failed_count += 1
                await file.close()
                continue

            if os.path.splitext(filename)[1].lower() not in ALLOWED_EXTENSIONS:
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": "Unsupported file format. Only PDF, TXT, and MD are allowed.",
                })
                failed_count += 1
                await file.close()
                continue

            try:
                await run_in_threadpool(_save_upload_sync, file, file_path)
                files_to_ingest.append((filename, file_path))
            except Exception as save_err:
                print(f"Error saving file {filename}: {save_err}")
                results_details.append({"filename": filename, "status": "failed", "error": "Failed to save uploaded file."})
                failed_count += 1
            finally:
                await file.close()

        for filename, file_path in files_to_ingest:
            try:
                outcome = await run_in_threadpool(
                    _ingest_saved_file_sync,
                    filename,
                    file_path,
                    use_postgres,
                    workspace_id,
                    user_chroma_path,
                )
                results_details.append(outcome["detail"])
                if outcome["status"] == "success":
                    success_count += 1
                else:
                    failed_count += 1
            except Exception as process_err:
                print(f"Error processing document {filename}: {process_err}")
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": _format_ingestion_error(process_err),
                })
                failed_count += 1

        chunk_count, updated_docs = await run_in_threadpool(
            pg_get_stats if use_postgres else get_db_stats_helper,
            workspace_id if use_postgres else user_chroma_path,
        )
        return {
            "status": "completed",
            "summary": {"success_count": success_count, "failed_count": failed_count},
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


@router.post("/query", response_model=QueryResponse)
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


@router.post("/query/stream")
def query_stream_endpoint(
    payload: QueryRequest,
    current_user: dict = Depends(get_current_user),
):
    """Stream synthesized RAG response tokens over Server-Sent Events."""
    query_text = payload.query.strip()
    if not query_text:
        raise HTTPException(status_code=400, detail="Query text cannot be empty.")

    user_chroma_path = "" if is_postgres_enabled() else get_user_workspace(current_user)[1]
    workspace_id = current_user["id"]

    def event_generator():
        try:
            for token in stream_rag_query(
                query_text,
                k=10,
                chroma_path=user_chroma_path,
                workspace_id=workspace_id,
            ):
                yield f"data: {json.dumps({'token': token})}\n\n"
        except Exception as e:
            print(f"Streaming query error: {e}")
            yield f"data: {json.dumps({'error': 'Failed to execute retrieval query.'})}\n\n"
        finally:
            yield f"data: {json.dumps({'done': True})}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.delete("/documents/{filename}")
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
            deleted, chunk_count, updated_docs = await run_in_threadpool(
                pg_delete_document_and_get_stats, safe_filename, workspace_id
            )
            if deleted == 0:
                raise HTTPException(status_code=404, detail=f"Document '{safe_filename}' not found.")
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


@router.post("/reset")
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
