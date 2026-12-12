import argparse
import os

from app.core.config import CHROMA_PATH, DATA_PATH
from app.rag.ingestion import (  # noqa: F401 - re-exported for CLI & backwards compatibility
    ALLOWED_EXTENSIONS,
    add_to_chroma,
    calculate_chunk_ids,
    clear_database,
    delete_document_chunks,
    load_documents,
    load_single_document,
    resolve_safe_data_path,
    sanitize_filename,
    split_documents,
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="Reset the database.")
    args = parser.parse_args()
    if args.reset:
        print("Clearing Database")
        clear_database(CHROMA_PATH)

    os.makedirs(DATA_PATH, exist_ok=True)
    os.makedirs(CHROMA_PATH, exist_ok=True)

    documents = load_documents(DATA_PATH)
    if not documents:
        print("No documents found. Add some PDFs or TXT files to the 'data/' directory.")
        return

    chunks = split_documents(documents)
    add_to_chroma(chunks, CHROMA_PATH)


if __name__ == "__main__":
    main()
