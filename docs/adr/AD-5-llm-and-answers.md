# AD-5: One OpenAI-compatible provider, structured outputs, temperature 0
**Status:** accepted

**Decision.** All model talk goes through `providers/llm.py` using the OpenAI client. Cloud (Gemini) or local (Ollama) is chosen only in `.env`. We set our own timeout (30 s) and retries (1) because the library's defaults can make one question wait for half an hour. Answers are a Pydantic form (`answer`, `sources`, `answered`) sent as a JSON schema; our code keeps only source numbers that point at evidence we really sent. Temperature 0. Prompts are versioned files (`app/prompts/answer/v1`). If search found nothing the model is **not called**.

**Cloud vs local.** Cloud: better Arabic and speed, the question leaves the clinic, rate limits. Local: private and free, weak Arabic, 10–46 s per answer on a small CPU.

**Consequences.** + switching provider is a setting, not a rewrite. − structured outputs depend on the server's support.
