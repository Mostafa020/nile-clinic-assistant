# AD-1: Layers, with calls going one way
**Status:** accepted

**Context.** `ask.py` did everything in one function (Long Method, Divergent Change, Shotgun Surgery). We are about to add an API, a database, search and an agent.

**Options.** (a) keep growing one file; (b) layers with one job each.

**Decision.** `api/` (HTTP only) → `services/` (rules and the agent) → `providers/` (LLM, embeddings, reranker) and `repositories/` (the only code that speaks SQL). `core/` (settings, logging, enums, errors) and `prompts/` are used by all. Outer layers call inner ones, never back. Services never import FastAPI.

**Consequences.** + services are testable with a fake LLM; switching the LLM touches one file; the repository layer is the only one that changed when bookings moved to PostgreSQL. − more files before the first feature.
