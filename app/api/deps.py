"""Dependency injection: a route asks for what it needs; tests hand in fakes."""
from functools import lru_cache

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.providers.embeddings import get_embedder
from app.providers.llm import LLMProvider
from app.providers.reranker import get_reranker
from app.services.answer import AnswerService
from app.services.booking import BookingService
from app.services.documents import DocumentService
from app.services.search import SearchService


@lru_cache
def get_llm() -> LLMProvider:
    return LLMProvider(get_settings())


def booking_service(db: Session = Depends(get_db)) -> BookingService:
    return BookingService(db)


def search_service(db: Session = Depends(get_db), s: Settings = Depends(get_settings)) -> SearchService:
    return SearchService(db, s, get_embedder(), get_reranker())


def document_service(db: Session = Depends(get_db), s: Settings = Depends(get_settings)) -> DocumentService:
    return DocumentService(db, s, get_embedder())


def answer_service(search: SearchService = Depends(search_service), s: Settings = Depends(get_settings)) -> AnswerService:
    return AnswerService(search, get_llm(), s)
