"""Hybrid search: meaning + exact words, fused with RRF, reordered by a reranker,
with a measured threshold so we can say "nothing found".

Funnel: 53 chunks -> two cheap searches -> RRF keeps 20 -> reranker scores -> threshold.
"""
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.models import Chunk
from app.providers.embeddings import EmbeddingProvider
from app.providers.reranker import Reranker
from app.repositories.knowledge import ChunkRepository, like_search

RRF_K = 60


@dataclass
class Hit:
    chunk_id: int
    document: str
    section: str | None
    page: int | None
    text: str
    score: float


@dataclass
class SearchResult:
    found: bool
    hits: list[Hit]


def rrf(rankings: list[list[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal Rank Fusion: lists have scores on different scales, but PLACES can be added."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for place, cid in enumerate(ranking, start=1):
            scores[cid] = scores.get(cid, 0.0) + 1 / (k + place)
    return sorted(scores, key=lambda c: scores[c], reverse=True)


class SearchService:
    def __init__(self, db: Session, settings: Settings, embedder: EmbeddingProvider | None = None,
                 reranker: Reranker | None = None):
        self.db, self.s = db, settings
        self.chunks = ChunkRepository(db)
        self._embedder, self._reranker = embedder, reranker

    def search(self, question: str, limit: int = 5, mode: str = "rerank") -> SearchResult:
        """mode: like | meaning | words | hybrid | rerank (the last one is production; others are for labs)."""
        pool = self._candidates(question, mode)
        if mode != "rerank":
            return SearchResult(bool(pool[:limit]), [self._hit(c, 0.0) for c in pool[:limit]])
        pool = pool[:20]
        if not pool:
            return SearchResult(False, [])
        scores = self._reranker.score(question, [c.text for c in pool])  # type: ignore[union-attr]
        ranked = sorted(zip(pool, scores), key=lambda p: p[1], reverse=True)
        kept = [(c, sc) for c, sc in ranked if sc >= self.s.SEARCH_THRESHOLD][:limit]
        return SearchResult(bool(kept), [self._hit(c, sc) for c, sc in kept])

    def best_scores(self, question: str) -> list[float]:
        """For labs/threshold.py: the reranker's scores of the top candidates, best first."""
        pool = self._candidates(question, "rerank")[:20]
        return sorted(self._reranker.score(question, [c.text for c in pool]), reverse=True) if pool else []  # type: ignore[union-attr]

    # ------------------------------------------------------------------
    def _candidates(self, question: str, mode: str) -> list[Chunk]:
        if mode == "like":
            return like_search(self.db, question)
        if mode == "meaning":
            return self.chunks.search_by_meaning(self._embedder.embed_query(question))  # type: ignore[union-attr]
        if mode == "words":
            return self.chunks.search_by_words(question)
        meaning = self.chunks.search_by_meaning(self._embedder.embed_query(question))  # type: ignore[union-attr]
        words = self.chunks.search_by_words(question)
        order = rrf([[c.id for c in meaning], [c.id for c in words]])
        by_id = {c.id: c for c in meaning + words}
        return [by_id[i] for i in order]

    @staticmethod
    def _hit(c: Chunk, score: float) -> Hit:
        return Hit(c.id, c.document.name, c.section, c.page, c.text, round(score, 4))
