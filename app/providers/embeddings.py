"""Embeddings. One class owns E5's rules: "query: " and "passage: " labels."""
from functools import lru_cache

from app.core.config import get_settings


class EmbeddingProvider:
    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # heavy import, loaded lazily
        self.model = SentenceTransformer(model_name)

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode([f"passage: {t}" for t in texts], normalize_embeddings=True)
        return [v.tolist() for v in vecs]

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode(f"query: {text}", normalize_embeddings=True).tolist()


@lru_cache
def get_embedder() -> EmbeddingProvider:
    return EmbeddingProvider(get_settings().EMBEDDING_MODEL)
