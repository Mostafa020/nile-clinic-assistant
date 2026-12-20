"""Getting documents in, safely and atomically.

Pipeline: allowlist -> look inside -> size -> fingerprint (idempotent) -> text -> clean -> chunk
-> embed (slow, OUTSIDE the transaction) -> new file first -> rows in ONE transaction -> old file last.
"""
import hashlib
import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.enums import DocumentType
from app.core.errors import NotFoundError, PayloadTooLarge, UnsupportedType, ValidationFailed
from app.core.text import clean_text, looks_broken_arabic
from app.db.models import Chunk, Document
from app.providers.embeddings import EmbeddingProvider
from app.repositories.knowledge import DocumentRepository
from app.services.chunker import Block, chunk_blocks, markdown_blocks

log = logging.getLogger(__name__)


@dataclass
class UploadResult:
    document: Document
    chunk_count: int
    created: bool
    warnings: list[str] = field(default_factory=list)


class DocumentService:
    def __init__(self, db: Session, settings: Settings, embedder: EmbeddingProvider):
        self.db, self.s, self.embedder = db, settings, embedder
        self.repo = DocumentRepository(db)

    # ------------------------------------------------------------------ public
    def upload(self, filename: str, data: bytes) -> UploadResult:
        doc_type = self._check_type(filename)                  # claim 1: extension, allowlist
        if len(data) > self.s.max_upload_bytes:                # claim 2: size (middleware stops it earlier)
            raise PayloadTooLarge(f"File is larger than {self.s.MAX_UPLOAD_MB} MB.")
        self._look_inside(doc_type, data)                      # claim 3: the content, not the header
        sha = hashlib.sha256(data).hexdigest()                 # the file is its own key
        same = self.repo.get_by_sha(sha)
        if same:
            self.db.rollback()
            n = len(same.chunks)
            return UploadResult(same, n, created=False)

        blocks, warnings = self._extract(doc_type, data)       # slow work: outside any transaction
        chunks = chunk_blocks(blocks, self.s.CHUNK_SIZE, self.s.CHUNK_OVERLAP)
        if not chunks:
            raise ValidationFailed("The file has no readable text.")
        vectors = self.embedder.embed_passages([c.text for c in chunks])

        old = self.repo.get_by_name(filename)                  # replace a document of the same name
        old_stored = old.stored_name if old else None
        stored_name = uuid.uuid4().hex                         # OUR name on disk: never the uploader's
        path = self._path(stored_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)                                 # 1) new file first
        try:
            if self.db.in_transaction():
                self.db.commit()
            with self.db.begin():                              # 2) rows, all or nothing
                if old:
                    self.repo.delete(old)
                doc = Document(name=Path(filename).name, stored_name=stored_name, type=doc_type.value, sha256=sha)
                rows = [Chunk(position=c.position, text=c.text, page=c.page, section=c.section, embedding=v)
                        for c, v in zip(chunks, vectors)]
                self.repo.add(doc, rows)
        except Exception:
            path.unlink(missing_ok=True)                       # a crash leaves at most a spare file
            raise
        if old_stored:                                         # 3) old file last
            self._path(old_stored).unlink(missing_ok=True)
        log.info("document stored: name=%s chunks=%d warnings=%d", doc.name, len(rows), len(warnings))
        return UploadResult(doc, len(rows), created=True, warnings=warnings)

    def delete(self, doc_id: uuid.UUID) -> None:
        doc = self.repo.get(doc_id)
        if not doc:
            return  # idempotent
        stored = doc.stored_name
        with self.db.begin() if not self.db.in_transaction() else self.db.begin_nested():
            self.repo.delete(doc)
        self.db.commit()
        self._path(stored).unlink(missing_ok=True)

    def get(self, doc_id: uuid.UUID) -> Document:
        doc = self.repo.get(doc_id)
        if not doc:
            raise NotFoundError("Document not found.")
        return doc

    # ------------------------------------------------------------------ checks
    def _check_type(self, filename: str) -> DocumentType:
        ext = Path(filename).suffix.lower().lstrip(".")
        try:
            return DocumentType(ext)
        except ValueError:
            allowed = ", ".join(t.value for t in DocumentType)
            raise UnsupportedType(f"Only these file types are accepted: {allowed}.") from None

    @staticmethod
    def _look_inside(doc_type: DocumentType, data: bytes) -> None:
        if doc_type is DocumentType.PDF:
            if not data.startswith(b"%PDF"):
                raise ValidationFailed("The file is not a real PDF.")
        else:
            if b"\x00" in data:
                raise ValidationFailed("The file is not a text file.")
            try:
                data.decode("utf-8")
            except UnicodeDecodeError:
                raise ValidationFailed("The text file must be UTF-8.") from None

    def _path(self, stored_name: str) -> Path:
        return self.s.UPLOAD_DIR / stored_name

    # ------------------------------------------------------------------ text
    def _extract(self, doc_type: DocumentType, data: bytes) -> tuple[list[Block], list[str]]:
        warnings: list[str] = []
        if doc_type is DocumentType.PDF:
            import fitz  # PyMuPDF keeps the real Arabic letters
            blocks: list[Block] = []
            try:
                pdf = fitz.open(stream=data, filetype="pdf")
            except Exception as exc:  # noqa: BLE001
                raise ValidationFailed("The PDF could not be opened.") from exc
            if pdf.page_count > 100:
                raise ValidationFailed("The PDF has too many pages (limit: 100).")
            for i, page in enumerate(pdf, start=1):
                text = clean_text(page.get_text())
                if looks_broken_arabic(text):
                    warnings.append(f"Page {i}: the Arabic text came out broken. Please upload the source file.")
                    continue  # fail loudly: we do not store broken text silently
                if text:
                    blocks.append(Block(text, page=i))
            return blocks, warnings
        text = clean_text(data.decode("utf-8"))
        if doc_type is DocumentType.MD:
            return markdown_blocks(text), warnings
        return [Block(text)], warnings
