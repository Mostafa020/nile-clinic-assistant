"""choose the "nothing found" threshold by MEASURING, not guessing.
Prints the best reranker score of every question, then tries thresholds.
The threshold belongs to the reranker model: change the model, run this again.

    python -m labs.threshold
"""
import json
from pathlib import Path

from app.core.config import get_settings
from app.db.session import new_session
from app.providers.embeddings import get_embedder
from app.providers.reranker import get_reranker
from app.services.search import SearchService


def main() -> None:
    qs = json.loads((Path(__file__).parent / "search_questions.json").read_text(encoding="utf-8"))
    with new_session() as db:
        svc = SearchService(db, get_settings(), get_embedder(), get_reranker())
        rows = [(q, (svc.best_scores(q["q"]) or [0.0])[0]) for q in qs]
    for q, best in sorted(rows, key=lambda r: r[1]):
        print(f"{best:6.3f}  {'ANSWERABLE  ' if q['expect'] else 'unanswerable'}  {q['q']}")
    ans = [b for q, b in rows if q["expect"]]
    unans = [b for q, b in rows if not q["expect"]]
    print("\nthreshold  answers kept  unanswerable refused")
    for t in (0.01, 0.02, 0.05, 0.1, 0.2, 0.3):
        kept = sum(b >= t for b in ans) / len(ans)
        refused = sum(b < t for b in unans) / max(len(unans), 1)
        print(f"{t:8.2f}  {kept:11.0%}  {refused:18.0%}")


if __name__ == "__main__":
    main()
