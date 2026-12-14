import os
import shutil
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_core.documents import Document

from app.core.config import ALLOWED_EXTENSIONS, CHROMA_PATH, DATA_PATH
from app.rag.embeddings import get_embedding_function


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


def _load_pdf_fast(file_path: str) -> list[Document]:
    """Extract PDF pages quickly using C-backed pypdfium2, falling back to PyPDFLoader."""
    try:
        import pypdfium2 as pdfium

        pdf = pdfium.PdfDocument(file_path)
        docs: list[Document] = []
        try:
            for page_idx in range(len(pdf)):
                page = pdf[page_idx]
                textpage = page.get_textpage()
                try:
                    text = textpage.get_text_bounded() or ""
                finally:
                    textpage.close()
                    page.close()
                if text.strip():
                    docs.append(
                        Document(
                            page_content=text,
                            metadata={"source": file_path, "page": page_idx},
                        )
                    )
        finally:
            pdf.close()
        return docs
    except Exception as fast_err:
        print(f"pypdfium2 fallback to PyPDFLoader for {file_path}: {fast_err}")
        return PyPDFLoader(file_path).load()


def load_single_document(file_path: str) -> list[Document]:
    """Load a single PDF, TXT, or MD document with multi-encoding fallback."""
    if file_path.lower().endswith(".pdf"):
        try:
            return _load_pdf_fast(file_path)
        except Exception as e:
            print(f"Error loading PDF {file_path}: {e}")
            return []

    for enc in ("utf-8", "latin-1", "cp1252", "utf-16"):
        try:
            return TextLoader(file_path, encoding=enc).load()
        except UnicodeDecodeError:
            continue
        except Exception as e:
            print(f"Error loading file {file_path} with {enc}: {e}")
            break

    print(f"Failed to decode text file {file_path} with any common encoding.")
    return []


def load_documents(data_path: str = DATA_PATH) -> list[Document]:
    """Load all supported documents from a directory."""
    documents = []
    if os.path.exists(data_path):
        for filename in os.listdir(data_path):
            file_path = os.path.join(data_path, filename)
            if not os.path.isfile(file_path):
                continue
            if os.path.splitext(filename)[1].lower() in ALLOWED_EXTENSIONS:
                loaded = load_single_document(file_path)
                if loaded:
                    documents.extend(loaded)
    return documents


def _pack_small_pages(documents: list[Document], max_chars: int = 950) -> list[Document]:
    """Pack consecutive short pages from the same source so sparse/slide PDFs don't waste embedding quota."""
    packed: list[Document] = []
    current_text = ""
    current_meta: dict | None = None

    for doc in documents:
        text = (doc.page_content or "").strip()
        if not text:
            continue
        meta = dict(doc.metadata or {})
        if (
            current_meta is not None
            and meta.get("source") == current_meta.get("source")
            and len(current_text) + len(text) + 2 <= max_chars
        ):
            current_text = f"{current_text}\n\n{text}"
        else:
            if current_meta is not None:
                packed.append(Document(page_content=current_text, metadata=current_meta))
            current_text = text
            current_meta = meta

    if current_meta is not None:
        packed.append(Document(page_content=current_text, metadata=current_meta))
    return packed


def split_documents(documents: list[Document]) -> list[Document]:
    """Pack sparse consecutive pages and split documents into overlapping chunks for RAG indexing."""
    packed_docs = _pack_small_pages(documents, max_chars=950)
    text_splitter = RecursiveCharacterTextSplitter(
        chunk_size=1000,
        chunk_overlap=150,
        length_function=len,
        is_separator_regex=False,
    )
    return text_splitter.split_documents(packed_docs)


def calculate_chunk_ids(chunks: list[Document]) -> list[Document]:
    """Assign deterministic `source:page:index` IDs to each document chunk."""
    last_page_id = None
    current_chunk_index = 0

    for chunk in chunks:
        source = chunk.metadata.get("source")
        page = chunk.metadata.get("page", 0)
        current_page_id = f"{source}:{page}"

        if current_page_id == last_page_id:
            current_chunk_index += 1
        else:
            current_chunk_index = 0

        chunk.metadata["id"] = f"{current_page_id}:{current_chunk_index}"
        last_page_id = current_page_id

    return chunks


def delete_document_chunks(filename: str, chroma_path: str = CHROMA_PATH) -> int:
    """Delete all chunks associated with a specific filename from ChromaDB."""
    try:
        if not os.path.exists(chroma_path) or not os.listdir(chroma_path):
            return 0
        from langchain_chroma import Chroma

        db = Chroma(persist_directory=chroma_path, embedding_function=get_embedding_function())
        db_data = db.get(include=["metadatas"])
        ids_to_delete = []
        if db_data["metadatas"]:
            for idx, meta in enumerate(db_data["metadatas"]):
                if meta and "source" in meta:
                    source_file = meta["source"].replace("\\", "/").split("/")[-1]
                    if source_file.lower() == filename.lower():
                        ids_to_delete.append(db_data["ids"][idx])

        if ids_to_delete:
            db.delete(ids=ids_to_delete)
            return len(ids_to_delete)
        return 0
    except Exception as e:
        print(f"Error deleting chunks for {filename}: {e}")
        return 0


def add_to_chroma(chunks: list[Document], chroma_path: str = CHROMA_PATH) -> None:
    """Upsert non-duplicate chunks into ChromaDB in batches."""
    from langchain_chroma import Chroma

    os.makedirs(chroma_path, exist_ok=True)
    db = Chroma(persist_directory=chroma_path, embedding_function=get_embedding_function())
    chunks_with_ids = calculate_chunk_ids(chunks)
    existing_ids = set(db.get(include=[])["ids"])

    new_chunks = [c for c in chunks_with_ids if c.metadata["id"] not in existing_ids]
    if not new_chunks:
        return

    new_chunk_ids = [c.metadata["id"] for c in new_chunks]
    batch_size = 100
    for i in range(0, len(new_chunks), batch_size):
        db.add_documents(new_chunks[i : i + batch_size], ids=new_chunk_ids[i : i + batch_size])


def clear_database(chroma_path: str = CHROMA_PATH) -> None:
    """Remove local ChromaDB directory."""
    if os.path.exists(chroma_path):
        shutil.rmtree(chroma_path)
