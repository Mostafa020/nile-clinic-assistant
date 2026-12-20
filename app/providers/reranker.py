"""Cross-encoder reranker: reads the question and ONE chunk together."""
import math
from functools import lru_cache

from app.core.config import get_settings


class Reranker:
    def __init__(self, model_name: str):
        from sentence_transformers import CrossEncoder
        self.model = CrossEncoder(model_name)

    def score(self, question: str, passages: list[str]) -> list[float]:
        """Scores in 0..1 (sigmoid of the model's logit). The threshold is measured on this scale."""
        raw = self.model.predict([(question, p) for p in passages])
        return [1 / (1 + math.exp(-float(x))) for x in raw]


@lru_cache
def get_reranker() -> Reranker:
    return Reranker(get_settings().RERANKER_MODEL)
