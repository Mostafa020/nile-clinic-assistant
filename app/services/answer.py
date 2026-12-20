"""Grounded answers: search first, then answer ONLY from the evidence, with sources.

Four problems, four lines of defence:
1. The model can't see our documents      -> search, then put the evidence on its desk.
2. No evidence, still an answer           -> nothing found: we say "I don't know" ourselves (no model call).
3. Code can't trust a letter              -> a Pydantic form (structured output).
4. The model's server fails               -> our own timeout/retries, then a clean 503 (LLMError).
"""
import logging
from dataclasses import dataclass, field

from pydantic import BaseModel, Field

from app.core.config import Settings
from app.core.text import is_arabic
from app.prompts import load_prompt
from app.providers.llm import LLMProvider
from app.services.search import Hit, SearchService

log = logging.getLogger(__name__)

IDK_EN = "I don't know. Please ask reception, they will be glad to help."
IDK_AR = "لا أعرف الإجابة. من فضلك اسأل الاستقبال وسيساعدونك."


class AnswerForm(BaseModel):
    """The form the model must fill. Our code checks every field."""
    answer: str = Field(description="The answer, in the language of the question.")
    sources: list[int] = Field(description="Numbers of the evidence pieces used, e.g. [1, 3].")
    answered: bool = Field(description="False if the evidence does not contain the answer.")


@dataclass
class Source:
    number: int
    document: str
    section: str | None
    page: int | None


@dataclass
class AnswerResult:
    answer: str
    answered: bool
    sources: list[Source] = field(default_factory=list)
    tokens: int = 0


def number_evidence(hits: list[Hit]) -> str:
    """Each chunk gets a number and where it came from. The model points at a number: that is a citation."""
    parts = []
    for i, h in enumerate(hits, start=1):
        where = h.document + (f" / {h.section}" if h.section else "") + (f" / page {h.page}" if h.page else "")
        parts.append(f"[{i}] ({where})\n{h.text}")
    return "\n\n".join(parts)


class AnswerService:
    def __init__(self, search: SearchService, llm: LLMProvider, settings: Settings):
        self.search, self.llm, self.s = search, llm, settings

    def answer(self, question: str) -> AnswerResult:
        idk = IDK_AR if is_arabic(question) else IDK_EN
        result = self.search.search(question, limit=5)
        if not result.found:
            log.info("nothing found: the model is not called")
            return AnswerResult(idk, answered=False)

        system = load_prompt("answer", self.s.PROMPT_VERSION, "system.txt").substitute()
        user = load_prompt("answer", self.s.PROMPT_VERSION, "user.txt").substitute(
            evidence=number_evidence(result.hits), question=question)
        form, reply = self.llm.parse(
            [{"role": "system", "content": system}, {"role": "user", "content": user}], AnswerForm)
        assert isinstance(form, AnswerForm)

        # The model proposes, our code checks: keep only numbers that point at evidence we really sent.
        valid = sorted({n for n in form.sources if 1 <= n <= len(result.hits)})
        if not form.answered or not valid:
            return AnswerResult(idk, answered=False, tokens=reply.total_tokens)
        sources = [Source(n, result.hits[n - 1].document, result.hits[n - 1].section, result.hits[n - 1].page)
                   for n in valid]
        return AnswerResult(form.answer, answered=True, sources=sources, tokens=reply.total_tokens)
