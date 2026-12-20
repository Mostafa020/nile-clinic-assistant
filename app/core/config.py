"""Single source of truth for settings.

Every value is typed and read once from .env. A typo or a bad value stops the
app at startup and names the field (fail early). Values are never printed.
"""
from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.enums import LogLevel


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="forbid", case_sensitive=True)

    # database
    DATABASE_URL: str
    SLOT_DAYS_AHEAD: int = Field(14, ge=1, le=60)

    # llm
    LLM_BASE_URL: str
    LLM_API_KEY: str
    LLM_MODEL: str
    LLM_TIMEOUT_SECONDS: float = Field(30, gt=0)
    LLM_MAX_RETRIES: int = Field(1, ge=0, le=5)
    LLM_TEMPERATURE: float = Field(0, ge=0, le=2)

    # search
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"
    RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"
    SEARCH_THRESHOLD: float = 0.05

    # documents
    MAX_UPLOAD_MB: int = Field(5, ge=1, le=100)
    CHUNK_SIZE: int = Field(800, ge=100)
    CHUNK_OVERLAP: int = Field(100, ge=0)
    UPLOAD_DIR: Path = Path("data/uploads")
    CLINIC_DOCS_DIR: Path = Path("data/clinic_docs")
    DOCTORS_FILE: Path = Path("data/doctors.json")

    # agent
    PROMPT_VERSION: str = "v1"
    AGENT_MAX_STEPS: int = Field(5, ge=1, le=20)
    AGENT_TOKEN_BUDGET: int = Field(5000, ge=500)
    HISTORY_WINDOW: int = Field(20, ge=2)

    # app
    LOG_LEVEL: LogLevel = LogLevel.INFO
    API_URL: str = "http://localhost:8000"

    @model_validator(mode="after")
    def _check(self):
        if self.CHUNK_OVERLAP * 2 >= self.CHUNK_SIZE:
            raise ValueError("CHUNK_OVERLAP must be less than half of CHUNK_SIZE")
        if not self.DOCTORS_FILE.parent.exists():
            raise ValueError(f"folder of DOCTORS_FILE does not exist: {self.DOCTORS_FILE.parent}")
        return self

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_MB * 1024 * 1024


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
