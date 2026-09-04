import os
import shutil
from typing import List
from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

# Import LangChain / RAG utilities
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_community.document_loaders import PyPDFLoader, TextLoader
from get_embedding_function import get_embedding_function
from populate_database import split_documents, add_to_chroma

# Define absolute paths to ensure robustness across different starting directories
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(SCRIPT_DIR)

# Load environment variables from backend or root
load_dotenv(os.path.join(SCRIPT_DIR, ".env"))
load_dotenv(os.path.join(PROJECT_ROOT, ".env"))

CHROMA_PATH = os.path.join(SCRIPT_DIR, "chroma")
DATA_PATH = os.path.join(SCRIPT_DIR, "data")

# Initialize FastAPI app
app = FastAPI(title="NovaQuest AI API", description="FastAPI Backend for NovaQuest AI - Zero-G Knowledge Engine (OpenAI Powered)")

# Add CORS middleware to support local frontend development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allows all origins for local development
    allow_credentials=True,
    allow_methods=["*"],  # Allows all methods (GET, POST, DELETE, etc.)
    allow_headers=["*"],  # Allows all headers
)

# Pydantic models for request/response bodies
class QueryRequest(BaseModel):
    query: str

class QueryResponse(BaseModel):
    answer: str
    sources: List[dict]

# Ensure folders exist
os.makedirs(DATA_PATH, exist_ok=True)
os.makedirs(CHROMA_PATH, exist_ok=True)


import urllib.parse

def sync_data_folder_with_chroma():
    """Ensure all physical files in `data/` directory are indexed into ChromaDB."""
    try:
        if not os.path.exists(DATA_PATH):
            os.makedirs(DATA_PATH, exist_ok=True)
            return

        # Get active document filenames in Chroma DB
        _, indexed_docs = get_db_stats_helper()
        indexed_docs_lower = set([d.lower() for d in indexed_docs])

        # Scan physical files in data/
        files_on_disk = [f for f in os.listdir(DATA_PATH) if os.path.isfile(os.path.join(DATA_PATH, f))]
        
        unindexed_files = [f for f in files_on_disk if f.lower() not in indexed_docs_lower and (f.lower().endswith('.pdf') or f.lower().endswith('.txt') or f.lower().endswith('.md'))]

        if unindexed_files:
            print(f"🔄 Syncing {len(unindexed_files)} unindexed file(s) from 'data/' folder into ChromaDB...")
            loaded_docs = []
            for filename in unindexed_files:
                file_path = os.path.join(DATA_PATH, filename)
                if file_path.lower().endswith(".pdf"):
                    loader = PyPDFLoader(file_path)
                else:
                    loader = TextLoader(file_path, encoding="utf-8")
                loaded_docs.extend(loader.load())
            
            if loaded_docs:
                chunks = split_documents(loaded_docs)
                add_to_chroma(chunks)
                print("✅ Auto-sync complete!")
    except Exception as e:
        print(f"Data sync error: {e}")


@app.on_event("startup")
async def startup_event():
    """Automatically sync files on server startup so no documents are lost after restarts."""
    sync_data_folder_with_chroma()


def get_db_stats_helper():
    """Helper to retrieve statistics about the active Chroma index."""
    try:
        if not os.path.exists(CHROMA_PATH) or not os.listdir(CHROMA_PATH):
            return 0, []
        
        embedding_function = get_embedding_function()
        db = Chroma(persist_directory=CHROMA_PATH, embedding_function=embedding_function)
        db_data = db.get(include=["metadatas"])
        
        chunk_count = len(db_data["ids"])
        
        # Extract unique document names from metadata
        sources = set()
        if db_data["metadatas"]:
            for meta in db_data["metadatas"]:
                if meta and "source" in meta:
                    sources.add(meta["source"].replace('\\', '/').split('/')[-1])
                    
        return chunk_count, sorted(list(sources))
    except Exception as e:
        print(f"Error getting DB stats: {e}")
        return 0, []


@app.get("/api/stats")
async def get_stats():
    """Retrieve active database statistics."""
    sync_data_folder_with_chroma()
    groq_key = os.getenv("GROQ_API_KEY")
    has_api_key = bool(groq_key and groq_key != "your_groq_api_key_here")
    chunk_count, doc_list = get_db_stats_helper()
    return {
        "connected": True,
        "has_api_key": has_api_key,
        "chunk_count": chunk_count,
        "documents": doc_list
    }


@app.post("/api/upload")
async def upload_files(files: List[UploadFile] = File(...)):
    """Upload documents and instantly parse, chunk, and index them into ChromaDB using clean UPSERT."""
    from populate_database import delete_document_chunks, load_single_document

    results_details = []
    success_count = 0
    failed_count = 0
    files_to_ingest = []

    try:
        for file in files:
            filename = file.filename
            ext = os.path.splitext(filename)[1].lower()
            
            # 1. Validation check
            if ext not in [".pdf", ".txt", ".md"]:
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": "Unsupported file format. Only PDF, TXT, and MD are allowed."
                })
                failed_count += 1
                continue
            
            file_path = os.path.join(DATA_PATH, filename)
            
            # 2. Upsert check: if it exists, delete its old vector chunks
            deleted_chunks = delete_document_chunks(filename)
            status_type = "updated (upserted)" if deleted_chunks > 0 else "inserted"

            # 3. Save the physical file locally (overwrite if exists)
            try:
                with open(file_path, "wb") as f:
                    shutil.copyfileobj(file.file, f)
                files_to_ingest.append((filename, file_path, status_type))
            except Exception as save_err:
                print(f"Error saving file {filename}: {save_err}")
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": f"Failed to save file: {str(save_err)}"
                })
                failed_count += 1

        # 4. Ingest/Process the files
        for filename, file_path, status_type in files_to_ingest:
            try:
                # Use robust loader from populate_database.py
                loaded = load_single_document(file_path)
                if loaded:
                    chunks = split_documents(loaded)
                    if chunks:
                        add_to_chroma(chunks)
                        results_details.append({
                            "filename": filename,
                            "status": status_type,
                            "chunks": len(chunks)
                        })
                        success_count += 1
                    else:
                        results_details.append({
                            "filename": filename,
                            "status": "failed",
                            "error": "Document could not be split into any valid text chunks."
                        })
                        failed_count += 1
                else:
                    results_details.append({
                        "filename": filename,
                        "status": "failed",
                        "error": "Failed to read document contents. Possible corruption or invalid file format."
                    })
                    failed_count += 1
            except Exception as process_err:
                print(f"Error processing document {filename}: {process_err}")
                results_details.append({
                    "filename": filename,
                    "status": "failed",
                    "error": f"Processing error: {str(process_err)}"
                })
                failed_count += 1

        chunk_count, updated_docs = get_db_stats_helper()
        return {
            "status": "completed",
            "summary": {
                "success_count": success_count,
                "failed_count": failed_count
            },
            "details": results_details,
            "chunk_count": chunk_count,
            "documents": updated_docs
        }
    except Exception as e:
        print(f"Bulk ingestion error: {e}")
        raise HTTPException(status_code=500, detail=str(e))



@app.post("/api/query", response_model=QueryResponse)
async def query_endpoint(payload: QueryRequest):
    """Execute similarity search against Chroma and synthesize answers via OpenAI GPT-4o-mini."""
    query_text = payload.query

    # 1. Verification checks
    groq_key = os.getenv("GROQ_API_KEY")
    has_api_key = bool(groq_key and groq_key != "your_groq_api_key_here")
    if not has_api_key:
        return QueryResponse(
            answer="❌ **API Key Error:** GROQ_API_KEY environment variable is not set or is still a placeholder. Please add your key to the `.env` file to enable the AI engine.",
            sources=[]
        )

    if not os.path.exists(CHROMA_PATH) or not os.listdir(CHROMA_PATH):
        return QueryResponse(
            answer="⚠️ **Database Empty:** No documents have been indexed yet. Please upload files in the sidebar to populate the knowledge base.",
            sources=[]
        )

    try:
        # 2. Search Chroma vector store
        embedding_function = get_embedding_function()
        db = Chroma(persist_directory=CHROMA_PATH, embedding_function=embedding_function)
        results = db.similarity_search_with_score(query_text, k=10)
        
        # Filter out chunks with low similarity (distance > 1.75)
        MAX_DISTANCE = 1.75
        relevant_results = [(doc, score) for doc, score in results if score <= MAX_DISTANCE]

        if len(relevant_results) == 0:
            return QueryResponse(
                answer="🔍 **No Results:** I couldn't find any relevant document snippets matching your query.",
                sources=[]
            )

        # 3. Build synthesis context
        context_text = "\n\n---\n\n".join([doc.page_content for doc, _score in relevant_results])
        
        # 4. Formulate LLM query
        from langchain_groq import ChatGroq
        from langchain_core.prompts import ChatPromptTemplate
        
        prompt_template = ChatPromptTemplate.from_template(
            "You are an expert AI assistant. Answer the user's question accurately based ONLY on the following context.\n\n"
            "CRITICAL LANGUAGE RULE:\n"
            "- Detect the exact language of the user's question.\n"
            "- If the user's question is in ENGLISH, you MUST respond ENTIRELY IN ENGLISH. Do NOT use Hindi or Hinglish words.\n"
            "- If the user's question is in HINDI or HINGLISH, respond in Hindi / Hinglish.\n\n"
            "If the context does not contain enough information to answer the question, clearly state: \"I could not find the answer in the provided documents.\"\n"
            "DO NOT make up or assume any information not explicitly stated in the context.\n\n"
            "Context:\n{context}\n\n---\n\nQuestion: {question}"
        )
        prompt = prompt_template.format(context=context_text, question=query_text)

        # 5. Call Groq API
        model = ChatGroq(
            model="openai/gpt-oss-20b", 
            groq_api_key=groq_key,
            temperature=0.2
        )
        response_metadata = model.invoke(prompt)
        response_text = response_metadata.content

        return QueryResponse(answer=response_text, sources=[])

    except Exception as e:
        print(f"Query execution error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/api/documents/{filename}")
async def delete_document(filename: str):
    """Delete a single document and all its corresponding vector chunks from the DB."""
    try:
        embedding_function = get_embedding_function()
        db = Chroma(persist_directory=CHROMA_PATH, embedding_function=embedding_function)
        
        # Get all records
        db_data = db.get(include=["metadatas"])
        ids_to_delete = []
        
        if db_data["metadatas"]:
            for idx, meta in enumerate(db_data["metadatas"]):
                if meta and "source" in meta:
                    source_file = meta["source"].replace('\\', '/').split('/')[-1]
                    if source_file == filename:
                        ids_to_delete.append(db_data["ids"][idx])
        
        # Perform deletion in vector store
        if ids_to_delete:
            db.delete(ids=ids_to_delete)
            print(f"Deleted {len(ids_to_delete)} chunks from Chroma for {filename}")
            
        # Delete file from local storage
        file_path = os.path.join(DATA_PATH, filename)
        if os.path.exists(file_path):
            os.remove(file_path)
            print(f"Deleted physical file {file_path}")
            
        chunk_count, updated_docs = get_db_stats_helper()
        return {
            "status": "success",
            "message": f"Successfully deleted '{filename}' from system databases.",
            "chunk_count": chunk_count,
            "documents": updated_docs
        }
    except Exception as e:
        print(f"Deletion error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/reset")
async def reset_database():
    """Completely wipe the Chroma database and all source files."""
    try:
        if os.path.exists(CHROMA_PATH):
            shutil.rmtree(CHROMA_PATH)
        if os.path.exists(DATA_PATH):
            shutil.rmtree(DATA_PATH)
            
        # Recreate empty folders
        os.makedirs(DATA_PATH, exist_ok=True)
        os.makedirs(CHROMA_PATH, exist_ok=True)
        
        return {
            "status": "success",
            "message": "Vector DB and source repository wiped successfully.",
            "chunk_count": 0,
            "documents": []
        }
    except Exception as e:
        print(f"Reset error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/load-sample")
async def load_sample():
    """Load the default Zero-G guidelines into the vector store as sample content."""
    sample_filename = "project_zerog_rules.md"
    sample_source_path = os.path.join(DATA_PATH, sample_filename)

    if not os.path.exists(sample_source_path):
        raise HTTPException(status_code=404, detail="Sample guide file not found on disk.")

    try:
        _, doc_list = get_db_stats_helper()
        if sample_filename not in doc_list:
            loader = TextLoader(sample_source_path, encoding="utf-8")
            loaded_docs = loader.load()
            chunks = split_documents(loaded_docs)
            add_to_chroma(chunks)
            
        chunk_count, updated_docs = get_db_stats_helper()
        return {
            "status": "success",
            "message": "Loaded zero-gravity guidelines sample file.",
            "chunk_count": chunk_count,
            "documents": updated_docs
        }
    except Exception as e:
        print(f"Sample loading error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("api:app", host="127.0.0.1", port=8000, reload=True)
