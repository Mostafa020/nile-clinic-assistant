# Nile Family Clinic Assistant

An assistant for a (fictional) clinic. It answers patients' questions **only from the clinic's own documents** (with the source, or an honest "I don't know"), checks doctors' **live schedule**, and **books, looks up, moves and cancels appointments, never without the patient's yes**. Arabic and English.

```
Chat UI (Streamlit) ──► API (FastAPI) ──► Services (rules + agent) ──► Providers ──► LLM / embeddings / reranker
                                                  └────────────► Repositories ──► PostgreSQL + pgvector
```

## Quick start

Requirements: Python 3.12, Docker, and either a Gemini API key (better Arabic) or [Ollama](https://ollama.com) with `qwen2.5:3b` (private, free).

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env                                   # then edit the LLM block (key or Ollama)
docker compose up -d db                                # PostgreSQL + pgvector

python -m scripts.setup_db                             # tables, doctors, slots for the next 14 days
python -m scripts.load_clinic_docs                     # upload data/clinic_docs (downloads the E5 model once)

uvicorn app.main:app --reload                          # API:  http://localhost:8000/docs
streamlit run app/ui/chat_page.py                      # chat: http://localhost:8501  (second terminal)
```

Everything in Docker (API + database): `docker compose up -d --build`, then run the two scripts with `docker compose exec api python -m scripts.setup_db` and `... scripts.load_clinic_docs`.

## Try it
- "Which doctors work on Thursday?" · "How much is a dermatology visit?" · "هل يوجد موقف سيارات؟"
- "Is Dr. Mona free on Sunday?" → "Book 18:00. Sara Ali, 01012345678" → a confirmation card → "yes" → `NFC-XXXXXX`.
- "Do you do LASIK?" → "I don't know…" (the model is not even called).

## Labs (against the running API)
| Command | Shows |
| --- | --- |
| `python -m labs.ask 1…4` | four naive attempts and why each fails |
| `python -m labs.attack_upload` | path-traversal name is neutralised |
| `python -m labs.rush` | 20 patients, 1 slot → one 201, nineteen 409 |
| `python -m labs.retry` / `labs.crash` | idempotency key, all-or-nothing reschedule |
| `python -m labs.check_all` | Safety net: runs the booking and upload rules against the running API |
| `python -m labs.search_eval rerank --misses` | hit@1 / hit@5 / MRR per method (`like`, `meaning`, `words`, `hybrid`, `rerank`) |
| `python -m labs.threshold` | choose `SEARCH_THRESHOLD` by measuring |
| `python -m labs.booking_flow` | the whole flow, measured |
| `python -m labs.stream "…"` / `python -m labs.trace` | SSE timing; read a saved conversation to find the failing layer |

Unit tests (no database needed): `pytest -q`.

## Layout
```
app/
  core/          settings (typed, fail early), enums, errors, logging, text helpers
  db/            SQLAlchemy models (7 tables), engine/session
  repositories/  the only code that speaks SQL
  providers/     LLM (OpenAI-compatible), embeddings (E5), reranker
  services/      booking · documents · chunker · search · answer · tools · agent
  prompts/       versioned prompt files
  api/           routes, schemas, middleware, dependencies
  ui/            Streamlit chat page (a plain API client)
labs/ scripts/ tests/ data/ docs/
```
Docs: [`docs/rfc-001.md`](docs/rfc-001.md) (requirements and constraints) · design decisions in [`docs/adr/`](docs/adr).

## Safety rules the code enforces
Answers come only from evidence or "I don't know" (C-1) · no medical advice (C-2) · **writes only after "yes"** (C-3) · only name and phone stored, passwords masked in logs (C-4) · LLM down → a clean 503 / `error` event (C-5) · new model = `.env` change (C-6).

> Educational prototype, not a medical decision system. The clinic and its doctors are fictional.
