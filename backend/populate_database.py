import argparse
import os
import shutil
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document
from get_embedding_function import get_embedding_function

# Define absolute paths to ensure robustness across different starting directories
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CHROMA_PATH = os.path.join(SCRIPT_DIR, "chroma")
DATA_PATH = os.path.join(SCRIPT_DIR, "data")
ALLOWED_EXTENSIONS = {".pdf", ".txt", ".md"}


def sanitize_filename(filename: str) -> str:
    """Return a safe single-segment filename or raise ValueError on invalid/traversal input."""
    if not filename or "\x00" in filename:
        raise ValueError("Invalid filename.")

    normalized = filename.replace("\\", "/").strip()
    if "/" in normalized or normalized in {".", ".."} or ".." in normalized.split("/"):
        raise ValueError(f"Unsafe filename rejected: '{filename}'")

    safe_name = os.path.basename(normalized)
    if not safe_name or safe_name in {".", ".."}:
        raise ValueError("Invalid filename.")
    return safe_name


def resolve_safe_data_path(filename: str, base_dir: str = DATA_PATH) -> tuple[str, str]:
    """Sanitize filename and verify resolved path remains strictly inside base_dir."""
    safe_name = sanitize_filename(filename)
    base_abs = os.path.abspath(base_dir)
    target_abs = os.path.abspath(os.path.join(base_abs, safe_name))
    if os.path.commonpath([base_abs, target_abs]) != base_abs:
        raise ValueError(f"Path traversal detected for filename: '{filename}'")
    return safe_name, target_abs

def main():
    # Check if database should be cleared (using --reset flag)
    parser = argparse.ArgumentParser()
    parser.add_argument("--reset", action="store_true", help="Reset the database.")
    args = parser.parse_args()
    if args.reset:
        print("Clearing Database")
        clear_database()

    # Create data directory if it doesn't exist
    if not os.path.exists(DATA_PATH):
        os.makedirs(DATA_PATH)
        print(f"Created '{DATA_PATH}' directory. Place your documents here.")

    # Create chroma directory if it doesn't exist
    if not os.path.exists(CHROMA_PATH):
        os.makedirs(CHROMA_PATH)

    # 1. Load documents
    documents = load_documents()
    if not documents:
        print("No documents found. Add some PDFs or TXT files to the 'data/' directory.")
        return

    # 2. Split documents into chunks
    chunks = split_documents(documents)

    # 3. Add to vector store
    add_to_chroma(chunks)


def load_single_document(file_path: str) -> list[Document]:
    """Loads a single document with robust error and encoding handling."""
    if file_path.lower().endswith(".pdf"):
        try:
            loader = PyPDFLoader(file_path)
            return loader.load()
        except Exception as e:
            print(f"Error loading PDF {file_path}: {e}")
            return []
    
    # Text / Markdown loading
    encodings = ["utf-8", "latin-1", "cp1252", "utf-16"]
    for enc in encodings:
        try:
            loader = TextLoader(file_path, encoding=enc)
            return loader.load()
        except UnicodeDecodeError:
            continue
        except Exception as e:
            print(f"Error loading file {file_path} with {enc}: {e}")
            break
            
    print(f"Failed to decode text file {file_path} with any common encoding.")
    return []


def delete_document_chunks(filename: str, chroma_path: str = CHROMA_PATH):
    """Deletes all chunks associated with a specific filename from ChromaDB."""
    try:
        if not os.path.exists(chroma_path) or not os.listdir(chroma_path):
            return 0
        from langchain_chroma import Chroma

        db = Chroma(
            persist_directory=chroma_path,
            embedding_function=get_embedding_function()
        )
        # Fetch all metadata from DB
        db_data = db.get(include=["metadatas"])
        ids_to_delete = []
        if db_data["metadatas"]:
            for idx, meta in enumerate(db_data["metadatas"]):
                if meta and "source" in meta:
                    source_file = meta["source"].replace('\\', '/').split('/')[-1]
                    if source_file.lower() == filename.lower():
                        ids_to_delete.append(db_data["ids"][idx])
        
        if ids_to_delete:
            db.delete(ids=ids_to_delete)
            print(f"Deleted {len(ids_to_delete)} existing chunks for {filename} from Chroma.")
            return len(ids_to_delete)
        return 0
    except Exception as e:
        print(f"Error deleting chunks for {filename}: {e}")
        return 0


def load_documents():
    documents = []
    if os.path.exists(DATA_PATH):
        for filename in os.listdir(DATA_PATH):
            file_path = os.path.join(DATA_PATH, filename)
            if not os.path.isfile(file_path):
                continue
            ext = os.path.splitext(filename)[1].lower()
            if ext in [".pdf", ".txt", ".md"]:
                loaded = load_single_document(file_path)
                if loaded:
                    documents.extend(loaded)
                    print(f"Loaded {len(loaded)} chunks/pages from {filename}")
    return documents



def split_documents(documents: list[Document]):
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=150,
        length_function=len,
        is_separator_regex=False,
    )
    chunks = text_splitter.split_documents(documents)
    print(f"Split {len(documents)} documents into {len(chunks)} chunks.")
    return chunks


def add_to_chroma(chunks: list[Document], chroma_path: str = CHROMA_PATH):
    # Load the existing database
    from langchain_chroma import Chroma

    os.makedirs(chroma_path, exist_ok=True)
    db = Chroma(
        persist_directory=chroma_path, 
        embedding_function=get_embedding_function()
    )

    # Calculate Page IDs
    chunks_with_ids = calculate_chunk_ids(chunks)

    # Add or Update the documents
    existing_items = db.get(include=[])  # ids are always returned by default
    existing_ids = set(existing_items["ids"])
    print(f"Number of existing documents in DB: {len(existing_ids)}")

    # Only add documents that do not exist in the DB
    new_chunks = []
    for chunk in chunks_with_ids:
        if chunk.metadata["id"] not in existing_ids:
            new_chunks.append(chunk)

    if len(new_chunks):
        print(f"Adding {len(new_chunks)} new chunks to the database...")
        new_chunk_ids = [chunk.metadata["id"] for chunk in new_chunks]
        
        # Batch insert to avoid size limits in SQLite/Chroma
        batch_size = 100
        for i in range(0, len(new_chunks), batch_size):
            batch_chunks = new_chunks[i : i + batch_size]
            batch_ids = new_chunk_ids[i : i + batch_size]
            db.add_documents(batch_chunks, ids=batch_ids)
        
        print("Database updated successfully!")
    else:
        print("No new documents to add. Database is up to date!")


def calculate_chunk_ids(chunks):
    # This will create IDs like "data/monopoly.pdf:6:2"
    # Page Source : Page Number : Chunk Index

    last_page_id = None
    current_chunk_index = 0

    for chunk in chunks:
        source = chunk.metadata.get("source")
        page = chunk.metadata.get("page", 0)
        current_page_id = f"{source}:{page}"

        # If the page ID is the same as the last one, increment the index
        if current_page_id == last_page_id:
            current_chunk_index += 1
        else:
            current_chunk_index = 0

        # Calculate the chunk ID
        chunk_id = f"{current_page_id}:{current_chunk_index}"
        last_page_id = current_page_id

        # Add it to the page metadata
        chunk.metadata["id"] = chunk_id

    return chunks


def clear_database():
    if os.path.exists(CHROMA_PATH):
        shutil.rmtree(CHROMA_PATH)
        print("Database wiped clean.")


if __name__ == "__main__":
    main()
