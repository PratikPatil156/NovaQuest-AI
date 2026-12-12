# NovaQuest AI: Multilingual RAG Document QA System

A self-hosted, privacy-first **Retrieval-Augmented Generation (RAG)** platform designed to query and analyze documents (such as resumes, project documentation, or technical manuals) using local embeddings and high-speed open-source language models. 

This project features a high-performance **FastAPI backend**, a modern **React + Vite frontend dashboard** with rich Markdown rendering, and a local **ChromaDB vector database**.

---

## 🚀 Key Features

*   **Multilingual Semantic Search:** Uses `paraphrase-multilingual-MiniLM-L12-v2` local embeddings to support queries in **English, Hindi, and Hinglish** (e.g., *"mene internship kiya hai kya?"*) matched against English documents.
*   **Cost-Free High-Speed Inference:** Powered by **Groq API** (`openai/gpt-oss-20b`) for ultra-fast, high-accuracy response generation and **HuggingFace** for free, local vector embedding generation (runs entirely on CPU).
*   **Authentication & Private Workspaces:** Mandatory email OTP verification on Sign Up and Forgot Password via **Brevo REST API** (`bcrypt` + JWT with SQLite or Neon PostgreSQL); each registered user gets an isolated workspace.
*   **LangSmith Observability:** Built-in tracing (`@traceable`) for hybrid retrieval (`HybridRetriever`) and Groq LLM generation (`NovaQuestRAG`) via `LANGSMITH_API_KEY`.
*   **Rich UI & Markdown Support:** React frontend with inline Markdown parsing (including GFM tables) for bold text, bullet lists, code blocks, and structured responses.
*   **High Precision Chunking:** Optimized text splitting (`chunk_size=1000`, `chunk_overlap=150`) to preserve section context across resumes and technical notes.
*   **Strict Grounding (Anti-Hallucination):** Prompts are constrained to answer questions *only* if the facts exist in the retrieved context. If the data isn't found, the system cleanly states it rather than hallucinating answers.
*   **Persistent Chat History:** Integrated client-side storage (`localStorage`) so your conversations survive browser refreshes or server restarts with automatic scroll positioning.
*   **Unit Testing Suite:** Includes automated test suite (`test_rag.py`) for verifying chunk ID calculation and metadata fallback safety using `pytest`.

---

## 📁 Project Architecture & Structure

```
NovaQuest-AI/
├── backend/
│   ├── api.py                      # Thin FastAPI entrypoint (`uvicorn api:app`)
│   ├── populate_database.py        # CLI wrapper for document ingestion
│   ├── query_data.py               # CLI wrapper for RAG queries
│   ├── get_embedding_function.py   # Wrapper for embedding selector
│   ├── pytest.ini
│   ├── requirements.txt            # Full local Python dependencies
│   ├── requirements-render.txt     # Lightweight Render Free-Tier dependencies
│   ├── app/
│   │   ├── main.py                 # FastAPI app factory, lifespan & CORS
│   │   ├── core/                   # config.py (env, LangSmith), database.py (SQLite/Neon)
│   │   ├── schemas/                # Pydantic models (auth.py, rag.py)
│   │   ├── services/               # auth_service.py, otp_service.py, email_service.py
│   │   ├── rag/                    # embeddings.py, ingestion.py, pgvector_store.py, retriever.py
│   │   └── routers/                # health.py, auth.py, documents.py
│   ├── tests/
│   │   └── test_rag.py             # Unit test suite (pytest)
│   ├── chroma/                     # Persistent local vector database
│   └── data/                       # Source document storage directory
├── frontend/
│   └── src/
│       ├── main.jsx
│       ├── App.jsx
│       ├── services/apiClient.js   # API URL builder & auth HTTP helpers
│       ├── hooks/useAuth.js        # Session & JWT state hook
│       ├── components/
│       │   ├── auth/               # AuthPage.jsx, PasswordField.jsx
│       │   ├── chat/               # ChatWindow.jsx
│       │   └── sidebar/            # Sidebar.jsx
│       └── styles/                 # base.css, auth.css, sidebar.css, chat.css
├── render.yaml                     # Render Blueprint (API + Static Frontend)
├── .env                            # Environment configuration & API keys
└── README.md
```

---

## 🛠️ Local Setup and Installation

### Prerequisites
*   Python 3.9 or higher
*   Node.js (v18+) and npm

### Step 1: Set Up API Keys
1. Get a free API Key from the [Groq Console](https://console.groq.com/keys).
2. Create/edit the `.env` file in the root directory and add your key:
    ```env
    GROQ_API_KEY=gsk_your_groq_api_key_here
    ```

### Step 2: Start the FastAPI Backend (Terminal 1)
Open a terminal in the `backend` folder and run:
```bash
# Enter backend directory
cd backend

# Install backend dependencies
pip install -r requirements.txt

# Start the API server
python api.py
```
*Note: The backend API will start on `http://127.0.0.1:8000`. On first launch, it will download the embedding model (~450MB) locally.*

### Step 3: Start the React Frontend (Terminal 2)
Open a second terminal window, navigate to the `frontend` folder, and run:
```bash
# Enter the frontend folder
cd frontend

# Install Node modules
npm install

# Start the Vite React development server
npm run dev
```
*The React UI will launch on `http://localhost:5173`. Open this URL in your web browser to start chatting!*

---

## ☁️ Deploy on Render + Neon (Free Tier)

1. Create a **Neon PostgreSQL** database at [neon.tech](https://neon.tech) and copy its connection string (`DATABASE_URL`).
2. Get a **HuggingFace Read Token** at [huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) (`HF_API_TOKEN`) so embeddings run via API within Render's 512 MB RAM limit.
3. On [Render](https://render.com), choose **New → Blueprint** and connect your GitHub repo (`render.yaml` is included):
   - **`novaquest-api` (Web Service):** Set `GROQ_API_KEY`, `DATABASE_URL`, `HF_API_TOKEN`, `BREVO_API_KEY`, `BREVO_SENDER_EMAIL`, `LANGSMITH_API_KEY` *(optional, for tracing)*, and `FRONTEND_URL` (your static site URL, e.g. `https://novaquest-web.onrender.com`).
   - **`novaquest-web` (Static Site):** Set `VITE_API_URL` to your backend service URL (e.g. `https://novaquest-api.onrender.com`).



