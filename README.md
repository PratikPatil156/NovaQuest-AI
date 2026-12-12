# NovaQuest AI: Multilingual RAG Document QA System

A self-hosted, privacy-first **Retrieval-Augmented Generation (RAG)** platform designed to query and analyze documents (such as resumes, project documentation, or technical manuals) using local embeddings and high-speed open-source language models. 

This project features a high-performance **FastAPI backend**, a modern **React + Vite frontend dashboard** with rich Markdown rendering, and a local **ChromaDB vector database**.

---

## 🚀 Key Features

*   **Multilingual Semantic Search:** Uses `paraphrase-multilingual-MiniLM-L12-v2` local embeddings to support queries in **English, Hindi, and Hinglish** (e.g., *"mene internship kiya hai kya?"*) matched against English documents.
*   **Cost-Free High-Speed Inference:** Powered by **Groq API** (`openai/gpt-oss-20b`) for ultra-fast, high-accuracy response generation and **HuggingFace** for free, local vector embedding generation (runs entirely on CPU).
*   **Authentication & Private Workspaces:** Sign Up / Sign In (bcrypt + JWT with SQLite user storage) plus a **Try as Guest** mode; each registered user gets an isolated document folder and ChromaDB vector index.
*   **Rich UI & Markdown Support:** React frontend with inline Markdown parsing (including GFM tables) for bold text, bullet lists, code blocks, and structured responses.
*   **High Precision Chunking:** Optimized text splitting (`chunk_size=1000`, `chunk_overlap=150`) to preserve section context across resumes and technical notes.
*   **Strict Grounding (Anti-Hallucination):** Prompts are constrained to answer questions *only* if the facts exist in the retrieved context. If the data isn't found, the system cleanly states it rather than hallucinating answers.
*   **Persistent Chat History:** Integrated client-side storage (`localStorage`) so your conversations survive browser refreshes or server restarts with automatic scroll positioning.
*   **Unit Testing Suite:** Includes automated test suite (`test_rag.py`) for verifying chunk ID calculation and metadata fallback safety using `pytest`.

---

## 📁 Project Architecture & Structure

```
NovaQuest-AI/
├── backend/                  # FastAPI Server & Python RAG Pipeline
│   ├── api.py                # FastAPI Web Server & API Endpoints
│   ├── auth.py               # SQLite User Store, Bcrypt Hashing & JWT Auth
│   ├── get_embedding_function.py # Local HuggingFace Embedding Function
│   ├── populate_database.py   # Document Chunking & ChromaDB Vector Indexing
│   ├── query_data.py          # CLI Terminal Interface for RAG Queries
│   ├── test_rag.py           # Unit Test Suite (pytest) for Chunking, Safety & Citations
│   ├── requirements.txt      # Python Dependencies
│   ├── samples/              # Built-in Sample Knowledge Base Templates
│   ├── chroma/               # Persistent Local Vector Database
│   └── data/                 # Source Document Storage Directory
├── frontend/                 # React.js + Vite Web Application Dashboard
├── .env                      # Environment Configuration & Groq API Key
└── README.md                 # Project Documentation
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



