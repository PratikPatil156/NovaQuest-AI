from langchain_core.documents import Document

from app.core.config import get_database_url
from app.rag.embeddings import get_embedding_function
from app.rag.ingestion import calculate_chunk_ids

_initialized_db_urls: set[str] = set()


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"


def init_pgvector_store(force: bool = False) -> None:
    """Ensure pgvector extension and rag_chunks table exist in Neon PostgreSQL (once per DB URL)."""
    db_url = get_database_url()
    if not db_url:
        return
    if not force and db_url in _initialized_db_urls:
        return
    import psycopg

    with psycopg.connect(db_url, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    id TEXT PRIMARY KEY,
                    workspace_id TEXT NOT NULL,
                    source TEXT NOT NULL,
                    page INTEGER NOT NULL DEFAULT 0,
                    content TEXT NOT NULL,
                    embedding vector(384) NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_rag_chunks_workspace ON rag_chunks (workspace_id)")
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunks_workspace_source ON rag_chunks (workspace_id, LOWER(source))"
            )
        conn.commit()
    _initialized_db_urls.add(db_url)


def pg_get_stats(workspace_id: str) -> tuple[int, list[str]]:
    """Return (chunk_count, sorted_filenames) for a user's workspace in PostgreSQL."""
    db_url = get_database_url()
    if not db_url:
        return 0, []
    import psycopg

    init_pgvector_store()
    with psycopg.connect(db_url, connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*), ARRAY_AGG(DISTINCT source) FROM rag_chunks WHERE workspace_id = %s",
                (workspace_id,),
            )
            row = cur.fetchone()

    count = int(row[0] or 0) if row else 0
    raw_sources = row[1] if row and row[1] else []
    docs = sorted({str(s).replace("\\", "/").split("/")[-1] for s in raw_sources if s})
    return count, docs


def _build_chunk_rows(
    chunks: list[Document],
    vectors: list[list[float]],
    workspace_id: str,
) -> list[tuple[str, str, str, int, str, str]]:
    rows = []
    for chunk, vec in zip(chunks, vectors):
        meta = chunk.metadata or {}
        raw_source = meta.get("source") or "Unknown"
        filename = str(raw_source).replace("\\", "/").split("/")[-1]
        page = int(meta.get("page", 0) or 0)
        chunk_id = f"{workspace_id}:{filename}:{page}:{meta.get('id', '').split(':')[-1]}"
        clean_content = (chunk.page_content or "").replace("\x00", "")
        rows.append((chunk_id, workspace_id, filename, page, clean_content, _vector_literal(vec)))
    return rows


def pg_add_chunks(chunks: list[Document], workspace_id: str) -> None:
    """Embed and batch-upsert document chunks into Neon pgvector for a specific workspace."""
    if not chunks:
        return
    import psycopg

    init_pgvector_store()
    chunks_with_ids = calculate_chunk_ids(chunks)
    vectors = get_embedding_function().embed_documents([c.page_content for c in chunks_with_ids])
    rows = _build_chunk_rows(chunks_with_ids, vectors, workspace_id)

    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO rag_chunks (id, workspace_id, source, page, content, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (id) DO UPDATE SET
                    content = EXCLUDED.content,
                    embedding = EXCLUDED.embedding
                """,
                rows,
            )
        conn.commit()


def pg_replace_document_chunks(filename: str, chunks: list[Document], workspace_id: str) -> bool:
    """Embed chunks first, then atomically replace old chunks for filename in one transaction.

    Returns True if an existing document was replaced (updated), False if newly inserted.
    """
    if not chunks:
        return False
    import psycopg

    init_pgvector_store()
    chunks_with_ids = calculate_chunk_ids(chunks)
    vectors = get_embedding_function().embed_documents([c.page_content for c in chunks_with_ids])
    rows = _build_chunk_rows(chunks_with_ids, vectors, workspace_id)

    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM rag_chunks WHERE workspace_id = %s AND LOWER(source) = LOWER(%s)",
                (workspace_id, filename),
            )
            was_updated = (cur.rowcount or 0) > 0
            cur.executemany(
                """
                INSERT INTO rag_chunks (id, workspace_id, source, page, content, embedding)
                VALUES (%s, %s, %s, %s, %s, %s::vector)
                ON CONFLICT (id) DO UPDATE SET
                    content = EXCLUDED.content,
                    embedding = EXCLUDED.embedding
                """,
                rows,
            )
        conn.commit()
    return was_updated


def pg_delete_document(filename: str, workspace_id: str) -> int:
    """Delete all chunks matching filename in the given workspace."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM rag_chunks WHERE workspace_id = %s AND LOWER(source) = LOWER(%s)",
                (workspace_id, filename),
            )
            deleted = cur.rowcount or 0
        conn.commit()
    return deleted


def pg_delete_document_and_get_stats(filename: str, workspace_id: str) -> tuple[int, int, list[str]]:
    """Delete a document and return (deleted_rows, chunk_count, docs) using one Neon connection."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM rag_chunks WHERE workspace_id = %s AND LOWER(source) = LOWER(%s)",
                (workspace_id, filename),
            )
            deleted = cur.rowcount or 0
            cur.execute(
                "SELECT COUNT(*), ARRAY_AGG(DISTINCT source) FROM rag_chunks WHERE workspace_id = %s",
                (workspace_id,),
            )
            row = cur.fetchone()
        conn.commit()

    count = int(row[0] or 0) if row else 0
    raw_sources = row[1] if row and row[1] else []
    docs = sorted({str(s).replace("\\", "/").split("/")[-1] for s in raw_sources if s})
    return deleted, count, docs


def pg_reset_workspace(workspace_id: str) -> None:
    """Delete all chunks belonging to a workspace."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM rag_chunks WHERE workspace_id = %s", (workspace_id,))
        conn.commit()


def pg_similarity_search(query_text: str, workspace_id: str, k: int = 20) -> list[tuple[Document, float]]:
    """Run pgvector cosine similarity search and convert distance to squared-L2-equivalent scale."""
    import psycopg

    init_pgvector_store()
    query_vec = get_embedding_function().embed_query(query_text)
    vec_str = _vector_literal(query_vec)

    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT source, page, content, (embedding <=> %s::vector) AS cos_dist
                FROM rag_chunks
                WHERE workspace_id = %s
                ORDER BY embedding <=> %s::vector
                LIMIT %s
                """,
                (vec_str, workspace_id, vec_str, k),
            )
            rows = cur.fetchall()

    return [
        (Document(page_content=content, metadata={"source": source, "page": page}), float(cos_dist) * 2.0)
        for source, page, content, cos_dist in rows
    ]


def pg_fetch_all_chunks(workspace_id: str) -> tuple[list[str], list[dict]]:
    """Fetch all chunk texts and metadata dicts for BM25 lexical scoring in a workspace."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url(), connect_timeout=15) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT source, page, content FROM rag_chunks WHERE workspace_id = %s",
                (workspace_id,),
            )
            rows = cur.fetchall()

    return [r[2] for r in rows], [{"source": r[0], "page": r[1]} for r in rows]
