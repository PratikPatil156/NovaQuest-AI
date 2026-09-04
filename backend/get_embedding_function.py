import os
from langchain_huggingface import HuggingFaceEmbeddings

_embedding_instance = None

def get_embedding_function():
    global _embedding_instance
    if _embedding_instance is None:
        _embedding_instance = HuggingFaceEmbeddings(
            model_name="paraphrase-multilingual-MiniLM-L12-v2",
            encode_kwargs={"normalize_embeddings": True}
        )
    return _embedding_instance