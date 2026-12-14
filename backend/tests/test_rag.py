import os
import pytest
from langchain_core.documents import Document

from app.core.config import configure_langsmith, get_database_url, is_postgres_enabled
from app.rag.embeddings import (
    GeminiRestEmbeddings,
    get_active_embedding_provider,
    get_embedding_function,
)
from app.rag.ingestion import (
    calculate_chunk_ids,
    resolve_safe_data_path,
    sanitize_filename,
    split_documents,
)
from app.rag.pgvector_store import _vector_literal
from app.rag.retriever import (
    bm25_rank_documents,
    extract_sources,
    stream_rag_query,
    tokenize_for_bm25,
)
from app.services.auth_service import (
    authenticate_user,
    create_access_token,
    create_user,
    decode_access_token,
    get_user_by_email,
    get_user_by_id,
    update_user_password,
)
from app.services.otp_service import generate_and_store_otp, verify_otp


def test_calculate_chunk_ids():
    chunk_1 = Document(page_content="Hello world chunk 1", metadata={"source": "data/test.pdf", "page": 0})
    chunk_2 = Document(page_content="Hello world chunk 2", metadata={"source": "data/test.pdf", "page": 0})
    chunk_3 = Document(page_content="Hello world chunk 3", metadata={"source": "data/test.pdf", "page": 1})

    result = calculate_chunk_ids([chunk_1, chunk_2, chunk_3])

    assert len(result) == 3
    assert result[0].metadata["id"] == "data/test.pdf:0:0"
    assert result[1].metadata["id"] == "data/test.pdf:0:1"
    assert result[2].metadata["id"] == "data/test.pdf:1:0"


def test_calculate_chunk_ids_missing_metadata():
    chunk_1 = Document(page_content="No metadata chunk", metadata={})
    result = calculate_chunk_ids([chunk_1])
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
    assert sources[0] == {"file": "JAVA.pdf", "page": 1, "snippet": "First snippet", "score": 0.42}
    assert sources[1] == {"file": "notes.md", "page": 1, "snippet": "Markdown note", "score": 0.85}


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

    assert bm25_rank_documents("Pratik college cgpa", docs, metas)[0][0] == 1
    assert bm25_rank_documents("mene internship kiya hai kya?", docs, metas)[0][0] == 2


def test_user_registration_login_and_jwt_roundtrip(tmp_path):
    db_file = str(tmp_path / "test_users.db")

    user = create_user("Pratik Patil", "Pratik@Example.com", "strongpass123", db_path=db_file)
    assert user["name"] == "Pratik Patil"
    assert user["email"] == "pratik@example.com"
    assert user["is_guest"] is False

    with pytest.raises(ValueError, match="already exists"):
        create_user("Another User", "pratik@example.com", "strongpass123", db_path=db_file)

    authed = authenticate_user("PRATIK@example.com", "strongpass123", db_path=db_file)
    assert authed is not None and authed["id"] == user["id"]
    assert authenticate_user("pratik@example.com", "wrongpass", db_path=db_file) is None
    assert get_user_by_id(user["id"], db_path=db_file) == user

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

    monkeypatch.setenv("DATABASE_URL", "postgresql://user:pass@ep-cool.neon.tech/neondbsslmode=require&channel_binding=require")
    assert get_database_url() == "postgresql://user:pass@ep-cool.neon.tech/neondb?sslmode=require&channel_binding=require"
    assert _vector_literal([0.1, -0.25, 1]) == "[0.10000000,-0.25000000,1.00000000]"


def test_otp_generation_verification_and_password_reset(tmp_path):
    db_file = str(tmp_path / "test_otp.db")

    reg_otp = generate_and_store_otp("Pratik@Example.com", purpose="register", db_path=db_file)
    assert len(reg_otp) == 6 and reg_otp.isdigit()

    bad = "000000" if reg_otp != "000000" else "111111"
    assert verify_otp("pratik@example.com", "register", bad, db_path=db_file) is False
    assert verify_otp("pratik@example.com", "register", reg_otp, db_path=db_file) is True
    assert verify_otp("pratik@example.com", "register", reg_otp, db_path=db_file) is False

    user = create_user("Pratik Patil", "pratik@example.com", "oldpass123", db_path=db_file)
    assert get_user_by_email("PRATIK@example.com", db_path=db_file)["id"] == user["id"]

    reset_otp = generate_and_store_otp("pratik@example.com", purpose="reset", db_path=db_file)
    assert verify_otp("pratik@example.com", "reset", reset_otp, db_path=db_file) is True
    update_user_password("pratik@example.com", "newpass456", db_path=db_file)

    assert authenticate_user("pratik@example.com", "oldpass123", db_path=db_file) is None
    assert authenticate_user("pratik@example.com", "newpass456", db_path=db_file) is not None


def test_otp_blocks_after_too_many_attempts_or_expiry(tmp_path):
    db_file = str(tmp_path / "test_otp_limits.db")

    expired_otp = generate_and_store_otp("user@example.com", purpose="register", db_path=db_file, ttl_minutes=-1)
    assert verify_otp("user@example.com", "register", expired_otp, db_path=db_file) is False

    code = generate_and_store_otp("user@example.com", purpose="register", db_path=db_file)
    bad = "999999" if code != "999999" else "888888"
    for _ in range(5):
        assert verify_otp("user@example.com", "register", bad, db_path=db_file) is False

    with pytest.raises(ValueError, match="Too many invalid OTP attempts"):
        verify_otp("user@example.com", "register", code, db_path=db_file)


def test_configure_langsmith_sets_tracing_when_key_present(monkeypatch):
    for var in [
        "LANGSMITH_API_KEY",
        "LANGCHAIN_API_KEY",
        "LANGSMITH_TRACING",
        "LANGCHAIN_TRACING_V2",
        "LANGSMITH_PROJECT",
        "LANGCHAIN_PROJECT",
    ]:
        monkeypatch.delenv(var, raising=False)

    assert configure_langsmith() is False

    monkeypatch.setenv("LANGSMITH_API_KEY", "lsv2_test_key")
    assert configure_langsmith() is True
    assert os.environ["LANGSMITH_TRACING"] == "true"
    assert os.environ["LANGCHAIN_TRACING_V2"] == "true"
    assert os.environ["LANGSMITH_PROJECT"] == "NovaQuest-AI"


def test_gemini_embedding_provider_selection_and_rest_client(monkeypatch):
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY", "HF_API_TOKEN", "HUGGINGFACEHUB_API_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    assert get_active_embedding_provider() == "local"

    monkeypatch.setenv("HF_API_TOKEN", "hf_test_token")
    assert get_active_embedding_provider() == "huggingface_endpoint"

    monkeypatch.setenv("GEMINI_API_KEY", "AIza_test_key")
    assert get_active_embedding_provider() == "gemini"
    emb = get_embedding_function()
    assert isinstance(emb, GeminiRestEmbeddings)

    calls = []

    class DummyResp:
        def __init__(self, status_code, body):
            self.status_code = status_code
            self._body = body
            self.text = str(body)

        def json(self):
            return self._body

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, headers, json))
        if url.endswith(":batchEmbedContents"):
            return DummyResp(
                200,
                {"embeddings": [{"values": [3.0, 4.0]}, {"values": [0.0, 5.0]}]},
            )
        return DummyResp(200, {"embedding": {"values": [6.0, 8.0]}})

    monkeypatch.setattr("app.rag.embeddings.requests.post", fake_post)

    doc_vecs = emb.embed_documents(["hello\nworld", "second doc"])
    assert len(doc_vecs) == 2
    assert pytest.approx(doc_vecs[0], rel=1e-6) == [0.6, 0.8]
    assert pytest.approx(doc_vecs[1], rel=1e-6) == [0.0, 1.0]
    assert calls[0][2]["requests"][0]["outputDimensionality"] == 384
    assert calls[0][2]["requests"][0]["taskType"] == "RETRIEVAL_DOCUMENT"

    q_vec = emb.embed_query("search query")
    assert pytest.approx(q_vec, rel=1e-6) == [0.6, 0.8]
    assert calls[1][2]["outputDimensionality"] == 384
    assert calls[1][2]["taskType"] == "RETRIEVAL_QUERY"


def test_stream_rag_query_yields_tokens(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    missing_key_chunks = list(stream_rag_query("What is NovaQuest?"))
    assert len(missing_key_chunks) == 1
    assert "GROQ_API_KEY" in missing_key_chunks[0]

    monkeypatch.setenv("GROQ_API_KEY", "gsk_test_key")
    monkeypatch.setattr(
        "app.rag.retriever._retrieve_relevant_chunks",
        lambda **kwargs: (
            [(Document(page_content="NovaQuest AI supports streaming.", metadata={"source": "notes.md", "page": 0}), 0.2)],
            False,
        ),
    )

    class DummyChunk:
        def __init__(self, content):
            self.content = content

    class DummyChatGroq:
        def __init__(self, **kwargs):
            self.streaming = kwargs.get("streaming")

        def stream(self, prompt):
            assert self.streaming is True
            assert "NovaQuest AI supports streaming." in prompt
            yield DummyChunk("NovaQuest ")
            yield DummyChunk("")
            yield DummyChunk("streams!")

    monkeypatch.setattr("app.rag.retriever.ChatGroq", DummyChatGroq)
    tokens = list(stream_rag_query("Does NovaQuest stream?"))
    assert tokens == ["NovaQuest ", "streams!"]


def test_split_documents_packs_small_pages():
    pages = [
        Document(page_content=f"Slide {i} concise summary text.", metadata={"source": "deck.pdf", "page": i})
        for i in range(6)
    ]
    other = Document(page_content="Separate file note.", metadata={"source": "other.md", "page": 0})
    chunks = split_documents(pages + [other])
    assert len(chunks) == 2
    assert chunks[0].metadata["source"] == "deck.pdf"
    assert chunks[0].metadata["page"] == 0
    assert "Slide 5 concise summary text." in chunks[0].page_content
    assert chunks[1].metadata["source"] == "other.md"
