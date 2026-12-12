import argparse
import sys

from app.rag.retriever import (  # noqa: F401 - re-exported for CLI & backwards compatibility
    bm25_rank_documents,
    configure_langsmith,
    execute_rag_query,
    extract_sources,
    query_rag,
    tokenize_for_bm25,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("query_text", type=str, help="The query prompt to ask the RAG model.")
    args = parser.parse_args()
    print("\n💡 Response:")
    print(query_rag(args.query_text))


if __name__ == "__main__":
    main()
