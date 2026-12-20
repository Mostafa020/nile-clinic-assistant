# AD-4: Hybrid search: meaning + words, fused with RRF, reranked, with a measured threshold
**Status:** accepted

**Context.** Patients ask in Arabic or English, in their own words, sometimes with exact codes (L-501). `LIKE` compares letters; meaning-only search confuses L-401 and L-501.

**Decision.** `multilingual-e5-small` embeddings (384 dims, HNSW index in pgvector) + PostgreSQL full-text search (English + simple) → Reciprocal Rank Fusion (k=60) → top 20 → `bge-reranker-v2-m3` cross-encoder → threshold on the **reranker score** (default 0.05). Nothing above the threshold means `found: false`.

**Measured** (`labs/search_eval.py`, then `labs/threshold.py`): re-run both after any change of model or documents, and update `SEARCH_THRESHOLD`.

**Consequences.** + codes and rewording both work; "nothing found" is an answer, not a failure. − two models to download and run (CPU is enough for this size).
