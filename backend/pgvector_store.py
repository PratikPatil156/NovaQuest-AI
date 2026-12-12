import os
from langchain_core.documents import Document
from get_embedding_function import get_embedding_function
from populate_database import calculate_chunk_ids


def get_database_url() -> str:
    """Return normalized PostgreSQL connection URL if configured."""
    url = (os.getenv("DATABASE_URL") or "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    return url


def is_postgres_enabled() -> bool:
    """Return True when a PostgreSQL DATABASE_URL is configured."""
    return bool(get_database_url())


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(x):.8f}" for x in vec) + "]"


def init_pgvector_store() -> None:
    """Ensure pgvector extension and rag_chunks table exist in Neon PostgreSQL."""
    db_url = get_database_url()
    if not db_url:
        return
    import psycopg

    with psycopg.connect(db_url) as conn:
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
            cur.execute(
                "CREATE INDEX IF NOT EXISTS idx_rag_chunks_workspace ON rag_chunks (workspace_id)"
            )
        conn.commit()


def pg_get_stats(workspace_id: str) -> tuple[int, list[str]]:
    """Return (chunk_count, sorted_filenames) for a user's workspace in PostgreSQL."""
    db_url = get_database_url()
    if not db_url:
        return 0, []
    import psycopg

    init_pgvector_store()
    with psycopg.connect(db_url) as conn:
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


def pg_add_chunks(chunks: list[Document], workspace_id: str) -> None:
    """Embed and upsert document chunks into Neon pgvector for a specific workspace."""
    if not chunks:
        return
    import psycopg

    init_pgvector_store()
    chunks_with_ids = calculate_chunk_ids(chunks)
    embedding_fn = get_embedding_function()

    texts = [c.page_content for c in chunks_with_ids]
    vectors = embedding_fn.embed_documents(texts)

    db_url = get_database_url()
    with psycopg.connect(db_url) as conn:
        with conn.cursor() as cur:
            for chunk, vec in zip(chunks_with_ids, vectors):
                meta = chunk.metadata or {}
                raw_source = meta.get("source") or "Unknown"
                filename = str(raw_source).replace("\\", "/").split("/")[-1]
                page = int(meta.get("page", 0) or 0)
                chunk_id = f"{workspace_id}:{filename}:{page}:{meta.get('id', '').split(':')[-1]}"
                cur.execute(
                    """
                    INSERT INTO rag_chunks (id, workspace_id, source, page, content, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s::vector)
                    ON CONFLICT (id) DO UPDATE SET
                        content = EXCLUDED.content,
                        embedding = EXCLUDED.embedding
                    """,
                    (chunk_id, workspace_id, filename, page, chunk.page_content, _vector_literal(vec)),
                )
        conn.commit()


def pg_delete_document(filename: str, workspace_id: str) -> int:
    """Delete all chunks matching filename in the given workspace."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM rag_chunks WHERE workspace_id = %s AND LOWER(source) = LOWER(%s)",
                (workspace_id, filename),
            )
            deleted = cur.rowcount or 0
        conn.commit()
    return deleted


def pg_reset_workspace(workspace_id: str) -> None:
    """Delete all chunks belonging to a workspace."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url()) as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM rag_chunks WHERE workspace_id = %s", (workspace_id,))
        conn.commit()


def pg_similarity_search(query_text: str, workspace_id: str, k: int = 20) -> list[tuple[Document, float]]:
    """Run pgvector cosine similarity search and convert distance to squared-L2-equivalent scale."""
    import psycopg

    init_pgvector_store()
    query_vec = get_embedding_function().embed_query(query_text)
    vec_str = _vector_literal(query_vec)

    with psycopg.connect(get_database_url()) as conn:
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

    results: list[tuple[Document, float]] = []
    for source, page, content, cos_dist in rows:
        doc = Document(page_content=content, metadata={"source": source, "page": page})
        # For unit vectors, squared L2 distance == 2 * cosine_distance
        results.append((doc, float(cos_dist) * 2.0))
    return results


def pg_fetch_all_chunks(workspace_id: str) -> tuple[list[str], list[dict]]:
    """Fetch all chunk texts and metadata dicts for BM25 lexical scoring in a workspace."""
    import psycopg

    init_pgvector_store()
    with psycopg.connect(get_database_url()) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT source, page, content FROM rag_chunks WHERE workspace_id = %s",
                (workspace_id,),
            )
            rows = cur.fetchall()

    docs = [r[2] for r in rows]
    metas = [{"source": r[0], "page": r[1]} for r in rows]
    return docs, metas
