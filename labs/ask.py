"""four naive attempts, four requirements. Each failure becomes a line in the RFC.

    python -m labs.ask 1   # ask the model directly        -> it guesses (never saw our clinic)
    python -m labs.ask 2   # paste the whole clinic file   -> works, but costs tokens on every question
    python -m labs.ask 3   # paste all documents           -> slow, expensive, middle gets missed
    python -m labs.ask 4   # ask it to book                -> it says "booked"; nothing was saved
"""
import sys
import time

from app.core.config import get_settings
from app.providers.llm import LLMProvider

QUESTION = "Is Dr. Mona Adel free on Sunday? Please book 18:00 for me, I am Sara Ali."


def main() -> None:
    attempt = sys.argv[1] if len(sys.argv) > 1 else "1"
    s = get_settings()
    llm = LLMProvider(s)
    context = ""
    if attempt in {"2", "3"}:
        files = [s.CLINIC_DOCS_DIR / "clinic_info.md"] if attempt == "2" else sorted(s.CLINIC_DOCS_DIR.glob("*.md"))
        context = "\n\n".join(f.read_text(encoding="utf-8") for f in files)
    q = QUESTION if attempt in {"1", "4"} else "Which doctors work on Thursday and how much is a visit?"
    messages = [{"role": "system", "content": f"You are a clinic receptionist.\n{context}"}, {"role": "user", "content": q}]
    t0 = time.perf_counter()
    reply = llm.chat(messages)
    print(f"Attempt {attempt}: {time.perf_counter() - t0:.1f}s, tokens in={reply.prompt_tokens} out={reply.completion_tokens}")
    print(reply.content)


if __name__ == "__main__":
    main()
