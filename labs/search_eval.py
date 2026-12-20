"""an exam with an answer key. Every search method sits the same exam.

    python -m labs.search_eval like|meaning|words|hybrid|rerank [--misses]

hit@1: the right chunk came first. hit@5: in the top 5. MRR: rewards being near the top.
Add your own questions to labs/search_questions.json: {"q": "...", "expect": "text that must be in the chunk"}
(expect = null for questions the documents cannot answer).
"""
import json
import sys
from pathlib import Path

from app.core.config import get_settings
from app.db.session import new_session
from app.providers.embeddings import get_embedder
from app.providers.reranker import get_reranker
from app.services.search import SearchService


def main() -> None:
    mode = sys.argv[1] if len(sys.argv) > 1 else "rerank"
    show_misses = "--misses" in sys.argv
    questions = json.loads((Path(__file__).parent / "search_questions.json").read_text(encoding="utf-8"))
    s = get_settings()
    with new_session() as db:
        svc = SearchService(db, s, get_embedder(), get_reranker())
        answerable = [q for q in questions if q["expect"]]
        h1 = h5 = 0
        mrr = 0.0
        for q in answerable:
            hits = svc.search(q["q"], limit=5, mode=mode).hits
            rank = next((i for i, h in enumerate(hits, 1) if q["expect"].lower() in h.text.lower()), None)
            h1 += rank == 1
            h5 += rank is not None
            mrr += 1 / rank if rank else 0
            if show_misses and rank != 1:
                print(f"rank={rank or '-'}  {q['q']}")
        n = len(answerable)
        print(f"[{mode}] questions={n}  hit@1={h1 / n:.0%}  hit@5={h5 / n:.0%}  MRR={mrr / n:.2f}")


if __name__ == "__main__":
    main()
