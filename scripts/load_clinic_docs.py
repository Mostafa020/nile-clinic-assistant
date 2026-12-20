"""Load the clinic's own documents (data/clinic_docs) into the database. Safe to run twice:
a file is its own key (sha256), so the same file again changes nothing.

    python -m scripts.load_clinic_docs
"""
import logging

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.db.session import new_session, wait_for_database
from app.providers.embeddings import get_embedder
from app.services.documents import DocumentService

log = logging.getLogger("load_docs")


def main() -> None:
    s = get_settings()
    setup_logging(s.LOG_LEVEL.value)
    wait_for_database()
    s.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    embedder = get_embedder()
    for path in sorted(s.CLINIC_DOCS_DIR.iterdir()):
        if path.suffix.lower().lstrip(".") not in {"pdf", "txt", "md"}:
            continue
        with new_session() as db:
            res = DocumentService(db, s, embedder).upload(path.name, path.read_bytes())
            log.info("%s: %s, %d chunks %s", path.name, "added" if res.created else "already there",
                     res.chunk_count, res.warnings or "")


if __name__ == "__main__":
    main()
