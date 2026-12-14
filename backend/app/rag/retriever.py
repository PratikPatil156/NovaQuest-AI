from collections import Counter
import math
import os
import re

from langchain_core.documents import Document
from langchain_core.prompts import ChatPromptTemplate
from langchain_groq import ChatGroq
from langsmith import traceable

from app.core.config import (
    CHROMA_PATH,
    GROQ_MODEL_NAME,
    MAX_DISTANCE,
    configure_langsmith,
    is_postgres_enabled,
)
from app.rag.embeddings import get_embedding_function
from app.rag.pgvector_store import pg_fetch_all_chunks, pg_similarity_search

PROMPT_TEMPLATE = """
You are an expert AI assistant. Answer the user's question accurately based ONLY on the following context.

CRITICAL LANGUAGE RULE:
- Detect the exact language of the user's question.
- If the user's question is in ENGLISH, you MUST respond ENTIRELY IN ENGLISH. Do NOT use Hindi or Hinglish words.
- If the user's question is in HINDI or HINGLISH, respond in Hindi / Hinglish.

FORMATTING RULES:
- Structure your response cleanly using Markdown so it is easy to scan.
- Start with a concise direct answer or summary.
- Use short headings (`###`), bullet points (`-`), bold key terms (`**term**`), and fenced code blocks (```) for code or SQL when helpful.
- Keep paragraphs short and well-spaced; avoid walls of unformatted text.

If the context does not contain enough information to answer the question, clearly state: "I could not find the answer in the provided documents."
DO NOT make up or assume any information not explicitly stated in the context.

Context:
{context}

---

Question: {question}
"""

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
    "from", "had", "has", "have", "he", "her", "his", "how", "i", "in", "is",
    "it", "its", "me", "my", "of", "on", "or", "our", "she", "that", "the",
    "their", "them", "they", "this", "to", "was", "were", "what", "when",
    "where", "which", "who", "why", "will", "with", "you", "your",
    "hai", "hain", "ho", "tha", "thi", "the", "ka", "ki", "ke", "ko", "kya",
    "kyu", "kyun", "kaise", "kab", "kaha", "kahan", "kaun", "main", "mene",
    "maine", "mujhe", "mera", "meri", "mere", "se", "pe", "par", "aur", "ya",
    "bhi", "kar", "karo", "kiya", "kiye", "hoga", "hogi", "honge", "nhi", "nahi",
}


def tokenize_for_bm25(text: str) -> list[str]:
    """Extract lowercase alphanumeric tokens and drop common stopwords when possible."""
    tokens = re.findall(r"[a-z0-9]+", (text or "").lower())
    filtered = [t for t in tokens if t not in _STOPWORDS]
    return filtered if filtered else tokens


def bm25_rank_documents(
    query_text: str,
    documents: list[str],
    metadatas: list[dict],
    k1: float = 1.5,
    b: float = 0.75,
) -> list[tuple[int, float]]:
    """Score and rank corpus chunks via BM25 over filename + chunk content."""
    query_tokens = tokenize_for_bm25(query_text)
    if not query_tokens or not documents:
        return []

    corpus_tokens: list[list[str]] = []
    doc_freqs: Counter[str] = Counter()

    for doc_text, meta in zip(documents, metadatas):
        raw_source = (meta or {}).get("source") or ""
        filename = str(raw_source).replace("\\", "/").split("/")[-1]
        tokens = tokenize_for_bm25(f"{filename} {filename} {doc_text or ''}")
        corpus_tokens.append(tokens)
        for tok in set(tokens):
            doc_freqs[tok] += 1

    num_docs = len(corpus_tokens)
    avg_dl = sum(len(t) for t in corpus_tokens) / max(num_docs, 1)
    scored: list[tuple[int, float]] = []
    unique_query_tokens = set(query_tokens)

    for idx, tokens in enumerate(corpus_tokens):
        if not tokens:
            continue
        tf = Counter(tokens)
        dl = len(tokens)
        score = 0.0
        matched_terms = 0
        for q_tok in unique_query_tokens:
            freq = tf.get(q_tok, 0)
            if freq == 0 and len(q_tok) >= 5:
                freq = sum(
                    cnt for tok, cnt in tf.items()
                    if len(tok) >= 5 and (q_tok.startswith(tok) or tok.startswith(q_tok))
                )
            if freq == 0:
                continue
            matched_terms += 1
            df = doc_freqs.get(q_tok, 0)
            if df == 0 and len(q_tok) >= 5:
                df = max(
                    (c for tok, c in doc_freqs.items() if len(tok) >= 5 and (q_tok.startswith(tok) or tok.startswith(q_tok))),
                    default=1,
                )
            idf = math.log(1.0 + (num_docs - df + 0.5) / (df + 0.5))
            denom = freq + k1 * (1.0 - b + b * (dl / max(avg_dl, 1.0)))
            score += idf * ((freq * (k1 + 1.0)) / max(denom, 1e-9))

        if score > 0.0:
            scored.append((idx, score * (1.0 + 0.25 * (matched_terms - 1))))

    scored.sort(key=lambda item: item[1], reverse=True)
    return scored


def fuse_hybrid_results(
    vector_candidates: list[tuple[Document, float]],
    all_docs: list[str],
    all_metas: list[dict],
    query_text: str,
    k: int = 10,
    max_distance: float = MAX_DISTANCE,
) -> list[tuple[Document, float]]:
    """Combine dense vector candidates and BM25 lexical ranking via Reciprocal Rank Fusion."""
    relevant_vector = [(doc, score) for doc, score in vector_candidates if score <= max_distance]
    bm25_ranked = bm25_rank_documents(query_text, all_docs, all_metas)

    if not relevant_vector and not bm25_ranked:
        return []

    rrf_k = 60.0
    fused_scores: dict[str, float] = {}
    best_docs: dict[str, tuple[Document, float]] = {}

    v_rank = 0
    for doc, dist in relevant_vector:
        content_key = (doc.page_content or "").strip()
        if not content_key or content_key in best_docs:
            continue
        v_rank += 1
        best_docs[content_key] = (doc, float(dist))
        fused_scores[content_key] = fused_scores.get(content_key, 0.0) + (1.0 / (rrf_k + v_rank))

    l_rank = 0
    for idx, _ in bm25_ranked:
        content_text = all_docs[idx] or ""
        content_key = content_text.strip()
        if not content_key:
            continue
        if content_key not in best_docs:
            meta = all_metas[idx] if idx < len(all_metas) and all_metas[idx] else {}
            best_docs[content_key] = (Document(page_content=content_text, metadata=meta), 1.0)
        l_rank += 1
        fused_scores[content_key] = fused_scores.get(content_key, 0.0) + (1.5 / (rrf_k + l_rank))
        if l_rank >= max(k * 2, 20):
            break

    ranked_keys = sorted(fused_scores.keys(), key=lambda key: fused_scores[key], reverse=True)
    return [best_docs[key] for key in ranked_keys[:k]]


def hybrid_retrieve(
    db,
    query_text: str,
    k: int = 10,
    max_distance: float = MAX_DISTANCE,
) -> list[tuple[Document, float]]:
    """Combine Chroma dense vector search with BM25 lexical ranking via Reciprocal Rank Fusion."""
    vector_candidates = db.similarity_search_with_score(query_text, k=max(k * 2, 20))
    db_data = db.get(include=["documents", "metadatas"])
    all_docs = db_data.get("documents") or []
    all_metas = db_data.get("metadatas") or [{} for _ in all_docs]
    return fuse_hybrid_results(vector_candidates, all_docs, all_metas, query_text, k=k, max_distance=max_distance)


def extract_sources(relevant_results) -> list[dict]:
    """Build deduplicated source citation entries from retrieved (Document, score) pairs."""
    sources = []
    seen = set()
    for doc, score in relevant_results:
        meta = doc.metadata or {}
        raw_source = meta.get("source") or "Unknown"
        filename = str(raw_source).replace("\\", "/").split("/")[-1]
        raw_page = meta.get("page")
        page = int(raw_page) + 1 if isinstance(raw_page, (int, float)) else 1
        snippet = doc.page_content.strip()
        dedup_key = (filename, page, snippet)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)
        sources.append({
            "file": filename,
            "page": page,
            "snippet": snippet,
            "score": round(float(score), 4),
        })
    return sources


@traceable(run_type="retriever", name="HybridRetriever")
def _retrieve_relevant_chunks(
    query_text: str,
    k: int,
    max_distance: float,
    chroma_path: str,
    workspace_id: str,
) -> tuple[list[tuple[Document, float]], bool]:
    """Run hybrid retrieval against Neon pgvector or ChromaDB. Returns (results, db_is_empty)."""
    if is_postgres_enabled():
        all_docs, all_metas = pg_fetch_all_chunks(workspace_id)
        if not all_docs:
            return [], True
        vector_candidates = pg_similarity_search(query_text, workspace_id, k=max(k * 2, 20))
        results = fuse_hybrid_results(
            vector_candidates, all_docs, all_metas, query_text, k=k, max_distance=max_distance
        )
        return results, False

    if not os.path.exists(chroma_path) or not os.listdir(chroma_path):
        return [], True

    from langchain_chroma import Chroma

    db = Chroma(persist_directory=chroma_path, embedding_function=get_embedding_function())
    return hybrid_retrieve(db, query_text, k=k, max_distance=max_distance), False


def _prepare_rag_prompt(
    query_text: str,
    k: int = 10,
    max_distance: float = MAX_DISTANCE,
    chroma_path: str = CHROMA_PATH,
    workspace_id: str = "guest",
) -> tuple[str | None, str | None, list[tuple[Document, float]], str]:
    """Retrieve relevant chunks and build prompt. Returns (prompt, fallback_answer, results, groq_key)."""
    configure_langsmith()
    groq_key = os.getenv("GROQ_API_KEY") or ""
    if not groq_key or groq_key == "your_groq_api_key_here":
        return (
            None,
            "❌ **API Key Error:** GROQ_API_KEY environment variable is not set or is still a placeholder. Please add your key to the `.env` file to enable the AI engine.",
            [],
            "",
        )

    relevant_results, is_empty = _retrieve_relevant_chunks(
        query_text=query_text,
        k=k,
        max_distance=max_distance,
        chroma_path=chroma_path,
        workspace_id=workspace_id,
    )
    if is_empty:
        return (
            None,
            "⚠️ **Database Empty:** No documents have been indexed yet. Please upload files in the sidebar to populate the knowledge base.",
            [],
            groq_key,
        )
    if not relevant_results:
        return (
            None,
            "🔍 **No Results:** I couldn't find any relevant document snippets matching your query.",
            [],
            groq_key,
        )

    context_blocks = []
    for doc, _ in relevant_results:
        raw_source = (doc.metadata or {}).get("source") or "Unknown"
        filename = str(raw_source).replace("\\", "/").split("/")[-1]
        context_blocks.append(f"[Document: {filename}]\n{doc.page_content}")
    context_text = "\n\n---\n\n".join(context_blocks)

    prompt = ChatPromptTemplate.from_template(PROMPT_TEMPLATE).format(
        context=context_text, question=query_text
    )
    return prompt, None, relevant_results, groq_key


@traceable(run_type="chain", name="NovaQuestRAG")
def execute_rag_query(
    query_text: str,
    k: int = 10,
    max_distance: float = MAX_DISTANCE,
    chroma_path: str = CHROMA_PATH,
    workspace_id: str = "guest",
) -> dict:
    """Execute hybrid retrieval and synthesize a grounded answer via Groq."""
    prompt, fallback_answer, relevant_results, groq_key = _prepare_rag_prompt(
        query_text=query_text,
        k=k,
        max_distance=max_distance,
        chroma_path=chroma_path,
        workspace_id=workspace_id,
    )
    if fallback_answer is not None or prompt is None:
        return {"answer": fallback_answer or "", "sources": []}

    model = ChatGroq(model=GROQ_MODEL_NAME, groq_api_key=groq_key, temperature=0.2)
    response = model.invoke(prompt)

    return {
        "answer": response.content,
        "sources": extract_sources(relevant_results),
    }


@traceable(run_type="chain", name="NovaQuestRAGStream")
def stream_rag_query(
    query_text: str,
    k: int = 10,
    max_distance: float = MAX_DISTANCE,
    chroma_path: str = CHROMA_PATH,
    workspace_id: str = "guest",
):
    """Stream grounded answer tokens progressively from Groq after hybrid retrieval."""
    prompt, fallback_answer, _, groq_key = _prepare_rag_prompt(
        query_text=query_text,
        k=k,
        max_distance=max_distance,
        chroma_path=chroma_path,
        workspace_id=workspace_id,
    )
    if fallback_answer is not None or prompt is None:
        if fallback_answer:
            yield fallback_answer
        return

    model = ChatGroq(model=GROQ_MODEL_NAME, groq_api_key=groq_key, temperature=0.2, streaming=True)
    for chunk in model.stream(prompt):
        content = getattr(chunk, "content", None)
        if content:
            yield str(content)


def query_rag(query_text: str) -> str:
    """CLI wrapper returning only the synthesized answer text."""
    return execute_rag_query(query_text, k=5)["answer"]
