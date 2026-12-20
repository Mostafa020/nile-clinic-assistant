"""Engine = the line to the database (made once). Session = one unit of work.

Two sessions per chat request: the clinic's data and the memory,
because their commits have different lifetimes.
"""
import logging
import time
from collections.abc import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings

log = logging.getLogger(__name__)
_engine: Engine | None = None
_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine, _factory
    if _engine is None:
        s = get_settings()
        _engine = create_engine(s.DATABASE_URL, pool_pre_ping=True)
        _factory = sessionmaker(_engine, expire_on_commit=False)
    return _engine


def new_session() -> Session:
    get_engine()
    assert _factory is not None
    return _factory()


def get_db() -> Iterator[Session]:
    """FastAPI dependency: one session per request."""
    session = new_session()
    try:
        yield session
    finally:
        session.close()


def get_memory_db() -> Iterator[Session]:
    """A second, separate session for conversation memory."""
    session = new_session()
    try:
        yield session
    finally:
        session.close()


def wait_for_database(tries: int = 10, delay: float = 1.0) -> None:
    """Startup check: PostgreSQL may still be starting. Fail loudly, never at booking time."""
    engine = get_engine()
    last: Exception | None = None
    for attempt in range(1, tries + 1):
        try:
            with engine.connect() as conn:
                conn.execute(text("select 1"))
            log.info("database ready: %s", engine.url.render_as_string(hide_password=True))
            return
        except Exception as exc:  # noqa: BLE001
            last = exc
            log.warning("database not ready (%d/%d): %s", attempt, tries, type(exc).__name__)
            time.sleep(delay)
    raise RuntimeError(
        f"Cannot reach the database at {engine.url.render_as_string(hide_password=True)} "
        f"({type(last).__name__}). Did you run `docker compose up -d db`?"
    )
