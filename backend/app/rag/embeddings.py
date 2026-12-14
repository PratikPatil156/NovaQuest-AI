import math
import os
import time

import requests
from langchain_core.embeddings import Embeddings

DEFAULT_GEMINI_EMBEDDING_MODEL = "gemini-embedding-001"
EMBEDDING_DIMENSION = 384

_embedding_instance = None
_embedding_cache_key = None


def _l2_normalize(vec: list[float]) -> list[float]:
    norm = math.sqrt(sum(float(x) * float(x) for x in vec))
    if norm <= 0:
        return [float(x) for x in vec]
    return [float(x) / norm for x in vec]


class GeminiRestEmbeddings(Embeddings):
    """Lightweight Gemini REST embedding client returning 384-dim L2-normalized vectors."""

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_EMBEDDING_MODEL,
        dimension: int = EMBEDDING_DIMENSION,
        timeout: int = 25,
    ):
        self.api_key = api_key
        self.model = model
        self.dimension = dimension
        self.timeout = timeout

    def _headers(self) -> dict[str, str]:
        return {
            "x-goog-api-key": self.api_key,
            "Content-Type": "application/json",
        }

    def _post_with_retry(self, url: str, payload: dict) -> dict:
        last_err = ""
        for attempt in range(3):
            try:
                resp = requests.post(url, headers=self._headers(), json=payload, timeout=self.timeout)
            except requests.RequestException as exc:
                last_err = f"Gemini embedding request failed: {exc}"
                if attempt < 2:
                    time.sleep(1.5 * (attempt + 1))
                    continue
                raise RuntimeError(last_err) from exc

            if resp.status_code == 200:
                return resp.json()

            last_err = f"Gemini embedding API error ({resp.status_code}): {resp.text[:400]}"
            print(last_err)
            if resp.status_code in {429, 503, 504} and attempt < 2:
                delay = (5.0 if resp.status_code == 429 else 2.0) * (attempt + 1)
                time.sleep(delay)
                continue
            raise RuntimeError(last_err)

        raise RuntimeError(last_err)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:batchEmbedContents"
        all_vectors: list[list[float]] = []
        batch_size = 50

        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            payload = {
                "requests": [
                    {
                        "model": f"models/{self.model}",
                        "content": {"parts": [{"text": (t or " ").replace("\n", " ").strip() or " "}]},
                        "taskType": "RETRIEVAL_DOCUMENT",
                        "outputDimensionality": self.dimension,
                    }
                    for t in batch
                ]
            }
            data = self._post_with_retry(url, payload)
            embeddings = data.get("embeddings") or []
            if len(embeddings) != len(batch):
                raise RuntimeError(
                    f"Gemini embedding count mismatch: expected {len(batch)}, got {len(embeddings)}"
                )
            for item in embeddings:
                all_vectors.append(_l2_normalize(item.get("values") or []))

        return all_vectors

    def embed_query(self, text: str) -> list[float]:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:embedContent"
        clean_text = (text or " ").replace("\n", " ").strip() or " "
        payload = {
            "model": f"models/{self.model}",
            "content": {"parts": [{"text": clean_text}]},
            "taskType": "RETRIEVAL_QUERY",
            "outputDimensionality": self.dimension,
        }
        data = self._post_with_retry(url, payload)
        values = (data.get("embedding") or {}).get("values") or []
        return _l2_normalize(values)


def get_active_embedding_provider() -> str:
    """Return active embedding backend name based on configured environment variables."""
    if (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip():
        return "gemini"
    if (os.getenv("HF_API_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN") or "").strip():
        return "huggingface_endpoint"
    return "local"


def get_embedding_function():
    """Return Gemini free-tier REST embeddings, HuggingFace Endpoint embeddings, or local MiniLM."""
    global _embedding_instance, _embedding_cache_key

    gemini_key = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
    hf_token = (os.getenv("HF_API_TOKEN") or os.getenv("HUGGINGFACEHUB_API_TOKEN") or "").strip()
    gemini_model = (os.getenv("GEMINI_EMBEDDING_MODEL") or DEFAULT_GEMINI_EMBEDDING_MODEL).strip()

    if gemini_key:
        desired_key = ("gemini", gemini_key, gemini_model)
    elif hf_token:
        desired_key = ("endpoint", hf_token)
    else:
        desired_key = ("local",)

    if _embedding_instance is None or _embedding_cache_key != desired_key:
        if gemini_key:
            _embedding_instance = GeminiRestEmbeddings(api_key=gemini_key, model=gemini_model)
        elif hf_token:
            from langchain_huggingface import HuggingFaceEndpointEmbeddings

            _embedding_instance = HuggingFaceEndpointEmbeddings(
                model="sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                huggingfacehub_api_token=hf_token,
            )
        else:
            try:
                from langchain_huggingface import HuggingFaceEmbeddings

                _embedding_instance = HuggingFaceEmbeddings(
                    model_name="paraphrase-multilingual-MiniLM-L12-v2",
                    encode_kwargs={"normalize_embeddings": True},
                )
            except ImportError as exc:
                raise RuntimeError(
                    "GEMINI_API_KEY is required in cloud deployment when sentence-transformers is not installed."
                ) from exc
        _embedding_cache_key = desired_key

    return _embedding_instance
