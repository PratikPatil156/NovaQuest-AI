import argparse
import os
import sys
from dotenv import load_dotenv
from langchain_chroma import Chroma
from langchain_groq import ChatGroq
from langchain_core.prompts import ChatPromptTemplate
from get_embedding_function import get_embedding_function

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


def query_rag(query_text: str):
    # Verify API key is present
    groq_key = os.getenv("GROQ_API_KEY")
    if not groq_key or groq_key == "your_groq_api_key_here":
        return "❌ Error: GROQ_API_KEY environment variable is not set. Please add it to your .env file."

    # Verify vector DB exists
    if not os.path.exists(CHROMA_PATH) or not os.listdir(CHROMA_PATH):
        return "⚠️ Error: Database is empty. Please run 'populate_database.py' first to ingest documents."

    # Load persistent vector database
    embedding_function = get_embedding_function()
    db = Chroma(persist_directory=CHROMA_PATH, embedding_function=embedding_function)

    # Search the DB (retrieve top 5 matching chunks with distance scores)
    results = db.similarity_search_with_score(query_text, k=5)
    
    # Filter out chunks with low similarity (distance > 1.75)
    MAX_DISTANCE = 1.75
    relevant_results = [(doc, score) for doc, score in results if score <= MAX_DISTANCE]

    if len(relevant_results) == 0:
        return "🔍 I could not find any relevant information matching your query in the provided documents."

    # Build context from relevant chunks
    context_text = "\n\n---\n\n".join([doc.page_content for doc, _score in relevant_results])
    
    # Format the prompt
    prompt_template = ChatPromptTemplate.from_template(PROMPT_TEMPLATE)
    prompt = prompt_template.format(context=context_text, question=query_text)

    # Load Groq LLM
    model = ChatGroq(
        model="openai/gpt-oss-20b", 
        groq_api_key=groq_key,
        temperature=0.2
    )

    # Get response from the model
    response_metadata = model.invoke(prompt)
    response_text = response_metadata.content

    return response_text


if __name__ == "__main__":
    main()
