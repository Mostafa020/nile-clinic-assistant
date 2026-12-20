import os

# Settings are read at import time of app.main; give tests a harmless environment.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://clinic:clinic@localhost:5432/clinic")
os.environ.setdefault("LLM_BASE_URL", "http://localhost:11434/v1")
os.environ.setdefault("LLM_API_KEY", "test")
os.environ.setdefault("LLM_MODEL", "test-model")
