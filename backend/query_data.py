import argparse
from collections import Counter
import math
import os
import re
import sys
from dotenv import load_dotenv
from langchain_core.documents import Document
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from get_embedding_function import get_embedding_function
from pgvector_store import (
    is_postgres_enabled,
    pg_fetch_all_chunks,
    pg_similarity_search,
)

# Reconfigure stdout to UTF-8 on Windows consoles to prevent UnicodeEncodeError on emojis
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

# Define absolute paths to ensure robustness across different starting directories
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

# Load environment variables from backend or root
load_dotenv(os.path.join(SCRIPT_DIR, ".env"))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

CHROMA_PATH = os.path.join(SCRIPT_DIR, "chroma")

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

def main():
    # Parse CLI arguments
    parser = argparse.ArgumentParser()
    parser.add_argument("query_text", type=str, help="The query prompt to ask the RAG model.")
    args = parser.parse_args()
    
    query_text = args.query_text
    response = query_rag(query_text)
    print("\n💡 Response:")
    print(response)


MAX_DISTANCE = 1.75
GROQ_MODEL_NAME = "openai/gpt-oss-20b"

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "do", "does", "for",
    "from", "had", "has", "have", "he", "her", "his", "how", "i", "in", "is",
    "it", "its", "me", "my", "of", "on", "or", "our", "she", "that", "the",
    "their", "them", "they", "this", "to", "was", "were", "what", "when",
    "where", "which", "who", "why", "will", "with", "you", "your",
    # Common Hindi / Hinglish stopwords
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
        # Repeat filename twice so entity/title matches in filenames count meaningfully
        combined_text = f"{filename} {filename} {doc_text or ''}"
        tokens = tokenize_for_bm25(combined_text)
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
                # Match morphological variants like "internship" <-> "intern", "projects" <-> "project"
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
            # Reward chunks/docs that cover more distinct query terms together
            coverage_boost = 1.0 + 0.25 * (matched_terms - 1)
            scored.append((idx, score * coverage_boost))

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
    for idx, _bm25_score in bm25_ranked:
        content_text = all_docs[idx] or ""
        content_key = content_text.strip()
        if not content_key:
            continue
        if content_key not in best_docs:
            meta = all_metas[idx] if idx < len(all_metas) and all_metas[idx] else {}
            best_docs[content_key] = (Document(page_content=content_text, metadata=meta), 1.0)
        l_rank += 1
        # Give lexical/BM25 strong weight so exact names/acronyms (e.g. "Pratik", "CGPA") surface reliably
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


def execute_rag_query(
    query_text: str,
    k: int = 10,
    max_distance: float = MAX_DISTANCE,
    chroma_path: str = CHROMA_PATH,
    workspace_id: str = "guest",
) -> dict:
    """Execute hybrid retrieval against Neon pgvector or ChromaDB and synthesize a grounded answer via Groq."""
    groq_key = os.getenv("GROQ_API_KEY")
    if not groq_key or groq_key == "your_groq_api_key_here":
        return {
            "answer": "❌ **API Key Error:** GROQ_API_KEY environment variable is not set or is still a placeholder. Please add your key to the `.env` file to enable the AI engine.",
            "sources": [],
        }

    if is_postgres_enabled():
        all_docs, all_metas = pg_fetch_all_chunks(workspace_id)
        if not all_docs:
            return {
                "answer": "⚠️ **Database Empty:** No documents have been indexed yet. Please upload files in the sidebar to populate the knowledge base.",
                "sources": [],
            }
        vector_candidates = pg_similarity_search(query_text, workspace_id, k=max(k * 2, 20))
        relevant_results = fuse_hybrid_results(
            vector_candidates, all_docs, all_metas, query_text, k=k, max_distance=max_distance
        )
    else:
        if not os.path.exists(chroma_path) or not os.listdir(chroma_path):
            return {
                "answer": "⚠️ **Database Empty:** No documents have been indexed yet. Please upload files in the sidebar to populate the knowledge base.",
                "sources": [],
            }

        from langchain_chroma import Chroma

        embedding_function = get_embedding_function()
        db = Chroma(persist_directory=chroma_path, embedding_function=embedding_function)
        relevant_results = hybrid_retrieve(db, query_text, k=k, max_distance=max_distance)

    if not relevant_results:
        return {
            "answer": "🔍 **No Results:** I couldn't find any relevant document snippets matching your query.",
            "sources": [],
        }

    context_blocks = []
    for doc, _score in relevant_results:
        raw_source = (doc.metadata or {}).get("source") or "Unknown"
        filename = str(raw_source).replace("\\", "/").split("/")[-1]
        context_blocks.append(f"[Document: {filename}]\n{doc.page_content}")
    context_text = "\n\n---\n\n".join(context_blocks)

    prompt_template = ChatPromptTemplate.from_template(PROMPT_TEMPLATE)
    prompt = prompt_template.format(context=context_text, question=query_text)

    model = ChatGroq(
        model=GROQ_MODEL_NAME,
        groq_api_key=groq_key,
        temperature=0.2,
    )
    response_metadata = model.invoke(prompt)
    return {
        "answer": response_metadata.content,
        "sources": extract_sources(relevant_results),
    }


def query_rag(query_text: str) -> str:
    """CLI wrapper returning only the synthesized answer text."""
    return execute_rag_query(query_text, k=5)["answer"]


if __name__ == "__main__":
    main()
