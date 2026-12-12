import os
import pytest
from langchain_core.documents import Document
from auth import (
    authenticate_user,
    create_access_token,
    create_user,
    decode_access_token,
    get_user_by_id,
)
from pgvector_store import _vector_literal, get_database_url, is_postgres_enabled
from populate_database import (
    calculate_chunk_ids,
    resolve_safe_data_path,
    sanitize_filename,
)
from query_data import bm25_rank_documents, extract_sources, tokenize_for_bm25


def test_calculate_chunk_ids():
    # GIVEN: A list of split document chunks
    chunk_1 = Document(page_content="Hello world chunk 1", metadata={"source": "data/test.pdf", "page": 0})
    chunk_2 = Document(page_content="Hello world chunk 2", metadata={"source": "data/test.pdf", "page": 0})
    chunk_3 = Document(page_content="Hello world chunk 3", metadata={"source": "data/test.pdf", "page": 1})

    chunks = [chunk_1, chunk_2, chunk_3]

    # WHEN: Calculating chunk IDs
    result = calculate_chunk_ids(chunks)

    # THEN: The IDs must be calculated correctly based on source:page:index format
    assert len(result) == 3
    assert result[0].metadata["id"] == "data/test.pdf:0:0"
    assert result[1].metadata["id"] == "data/test.pdf:0:1"
    assert result[2].metadata["id"] == "data/test.pdf:1:0"


def test_calculate_chunk_ids_missing_metadata():
    # GIVEN: Chunks with missing metadata keys (should fallback gracefully)
    chunk_1 = Document(page_content="No metadata chunk", metadata={})

    # WHEN: Calculating chunk IDs
    result = calculate_chunk_ids([chunk_1])

    # THEN: Fallback works and ID is generated
    assert len(result) == 1
    assert result[0].metadata["id"] == "None:0:0"


def test_sanitize_filename_allows_normal_names():
    assert sanitize_filename("resume.pdf") == "resume.pdf"
    assert sanitize_filename("  notes (1).md  ") == "notes (1).md"


@pytest.mark.parametrize(
    "bad_name",
    [
        "",
        "..",
        ".",
        "../secret.txt",
        "..\\secret.txt",
        "subdir/file.pdf",
        "C:\\temp\\file.pdf",
        "file\x00.pdf",
    ],
)
def test_sanitize_filename_rejects_traversal(bad_name):
    with pytest.raises(ValueError):
        sanitize_filename(bad_name)


def test_resolve_safe_data_path_stays_inside_base(tmp_path):
    safe_name, resolved = resolve_safe_data_path("guide.md", str(tmp_path))
    assert safe_name == "guide.md"
    assert resolved == os.path.abspath(os.path.join(str(tmp_path), "guide.md"))


def test_extract_sources_deduplicates_and_formats_pages():
    docs = [
        (Document(page_content="First snippet", metadata={"source": "C:\\docs\\JAVA.pdf", "page": 0}), 0.42),
        (Document(page_content="First snippet", metadata={"source": "C:\\docs\\JAVA.pdf", "page": 0}), 0.42),
        (Document(page_content="Markdown note", metadata={"source": "/tmp/notes.md"}), 0.85),
    ]

    sources = extract_sources(docs)

    assert len(sources) == 2
    assert sources[0] == {
        "file": "JAVA.pdf",
        "page": 1,
        "snippet": "First snippet",
        "score": 0.42,
    }
    assert sources[1] == {
        "file": "notes.md",
        "page": 1,
        "snippet": "Markdown note",
        "score": 0.85,
    }


def test_tokenize_for_bm25_filters_stopwords():
    tokens = tokenize_for_bm25("What is Pratik's college CGPA?")
    assert "pratik" in tokens
    assert "cgpa" in tokens
    assert "what" not in tokens
    assert "is" not in tokens


def test_bm25_rank_documents_matches_filename_and_acronyms():
    docs = [
        "SQL Student table and Apna College examples",
        "EDUCATION B.Tech in Computer Science CGPA: 7.9",
        "Experience: Junior Software Intern at Star Softech",
    ]
    metas = [
        {"source": "SQL (notes).pdf"},
        {"source": "Pratik_Patil_Resume.pdf"},
        {"source": "Pratik_Patil_Resume.pdf"},
    ]

    ranked_cgpa = bm25_rank_documents("Pratik college cgpa", docs, metas)
    assert ranked_cgpa[0][0] == 1

    ranked_intern = bm25_rank_documents("mene internship kiya hai kya?", docs, metas)
    assert ranked_intern[0][0] == 2


def test_user_registration_login_and_jwt_roundtrip(tmp_path):
    db_file = str(tmp_path / "test_users.db")

    user = create_user("Pratik Patil", "Pratik@Example.com", "strongpass123", db_path=db_file)
    assert user["name"] == "Pratik Patil"
    assert user["email"] == "pratik@example.com"
    assert user["is_guest"] is False

    # Duplicate email must be rejected
    with pytest.raises(ValueError, match="already exists"):
        create_user("Another User", "pratik@example.com", "strongpass123", db_path=db_file)

    # Authenticating with valid vs invalid passwords
    authed = authenticate_user("PRATIK@example.com", "strongpass123", db_path=db_file)
    assert authed is not None
    assert authed["id"] == user["id"]
    assert authenticate_user("pratik@example.com", "wrongpass", db_path=db_file) is None

    # Lookup by ID
    fetched = get_user_by_id(user["id"], db_path=db_file)
    assert fetched == user

    # JWT roundtrip
    token = create_access_token(user)
    decoded = decode_access_token(token)
    assert decoded["sub"] == user["id"]
    assert decoded["email"] == "pratik@example.com"
    assert decoded["is_guest"] is False


@pytest.mark.parametrize(
    "name,email,password",
    [
        ("A", "user@example.com", "password123"),
        ("Pratik", "invalid-email", "password123"),
        ("Pratik", "user@example.com", "short"),
    ],
)
def test_user_registration_validation(tmp_path, name, email, password):
    db_file = str(tmp_path / "test_users_validation.db")
    with pytest.raises(ValueError):
        create_user(name, email, password, db_path=db_file)


def test_pgvector_url_normalization_and_literal(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert is_postgres_enabled() is False
    assert get_database_url() == ""

    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@ep-cool.neon.tech/neondb?sslmode=require")
    assert is_postgres_enabled() is True
    assert get_database_url().startswith("postgresql://")
    assert _vector_literal([0.1, -0.25, 1]) == "[0.10000000,-0.25000000,1.00000000]"

