# AD-6: The agent loop by hand, not a framework
**Status:** accepted

**Decision.** A hand-written loop (`services/agent.py`): send the conversation, run the tools the model asks for, add the results, ask again; stop when the model answers without a tool. Bounds: at most 5 model calls and a token budget. Tools take the patient's words, not ids. Tool mistakes are returned as `{"error": ..., valid choices}`. **Writes** never run when the model asks: the code reads the database, saves a *pending action*, shows a confirmation card built from database values, and runs it only after a "yes" decided by our code; the pending action's id is the idempotency key, so a second "yes" does nothing. Memory = every message (with tool calls) saved in PostgreSQL, loaded as a window cut at a patient's message.

**Alternative.** A framework (LangGraph etc.): ready-made loop, tracing and graphs, but another library to learn, and its defaults decide what you do not see. This project chooses by hand so every step is visible; frameworks are good once you know what they do for you.

**Consequences.** + every step is in our log; our bounds, our confirmation. − we maintain it ourselves.
