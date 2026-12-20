import uuid

from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app.db.models import Chunk, Document


class DocumentRepository:
    def __init__(self, db: Session):
        self.db = db

    def get(self, doc_id: uuid.UUID) -> Document | None:
        return self.db.get(Document, doc_id)

    def get_by_sha(self, sha: str) -> Document | None:
        return self.db.scalar(select(Document).where(Document.sha256 == sha))

    def get_by_name(self, name: str) -> Document | None:
        return self.db.scalar(select(Document).where(Document.name == name))

    def list_all(self) -> list[tuple[Document, int]]:
        q = (select(Document, func.count(Chunk.id)).outerjoin(Chunk).group_by(Document.id)
             .order_by(Document.uploaded_at))
        return [(d, n) for d, n in self.db.execute(q)]

    def add(self, doc: Document, chunks: list[Chunk]) -> Document:
        self.db.add(doc)
        self.db.flush()
        for c in chunks:
            c.document_id = doc.id
        self.db.add_all(chunks)
        self.db.flush()
        return doc

    def delete(self, doc: Document) -> None:
        self.db.delete(doc)  # chunks go too (ON DELETE CASCADE)
        self.db.flush()


class ChunkRepository:
    def __init__(self, db: Session):
        self.db = db

    def search_by_meaning(self, query_vec: list[float], limit: int = 20) -> list[Chunk]:
        """pgvector: <=> is cosine distance (1 - similarity). HNSW index finds the closest points."""
        q = (select(Chunk).where(Chunk.embedding.is_not(None))
             .order_by(Chunk.embedding.cosine_distance(query_vec)).limit(limit))
        return list(self.db.scalars(q))

    def search_by_words(self, question: str, limit: int = 20) -> list[Chunk]:
        """Full-text search: tsquery = the question's words, @@ = do they match?"""
        tsq = func.plainto_tsquery("english", question).op("||")(func.plainto_tsquery("simple", question))
        q = (select(Chunk).where(Chunk.tsv.op("@@")(tsq))
             .order_by(func.ts_rank(Chunk.tsv, tsq).desc()).limit(limit))
        return list(self.db.scalars(q))

    def get_many(self, ids: list[int]) -> dict[int, Chunk]:
        return {c.id: c for c in self.db.scalars(select(Chunk).where(Chunk.id.in_(ids)))}


def like_search(db: Session, question: str, limit: int = 20) -> list[Chunk]:
    """Naive LIKE search (compares letters). Kept only as a baseline for the evaluation lab."""
    words = [w for w in question.replace("?", " ").split() if len(w) > 2]
    if not words:
        return []
    q = select(Chunk)
    from sqlalchemy import or_
    q = q.where(or_(*[Chunk.text.ilike(f"%{w}%") for w in words])).limit(limit)
    return list(db.scalars(q))
