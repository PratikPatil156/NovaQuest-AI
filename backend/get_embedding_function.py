import os

_embedding_instance = None
_embedding_mode = None


def get_embedding_function():
    """Return API embeddings when HF_API_TOKEN is set, otherwise local HuggingFace embeddings."""
    global _embedding_instance, _embedding_mode

    hf_token = (os.getenv("HF_API_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN") or "").strip()
    desired_mode = "endpoint" if hf_token else "local"

    if _embedding_instance is None or _embedding_mode != desired_mode:
        if hf_token:
            from langchain_huggingface import HuggingFaceEndpointEmbeddings

            _embedding_instance = HuggingFaceEndpointEmbeddings(
                model="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                huggingfacehub_api_token=hf_token,
            )
        else:
            from langchain_huggingface import HuggingFaceEmbeddings

            _embedding_instance = HuggingFaceEmbeddings(
                model_name="paraphrase-multilingual-MiniLM-L12-v2",
                encode_kwargs={"normalize_embeddings": True},
            )
        _embedding_mode = desired_mode

    return _embedding_instance
