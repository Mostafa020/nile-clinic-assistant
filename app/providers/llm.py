"""The only door to the language model.

Cloud (Gemini) or local (Ollama): both speak the OpenAI chat format, so switching is .env only.
Library defaults (10 min per try, 2 retries) are replaced by our own settings.
"""
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import openai
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.core.errors import LLMError

log = logging.getLogger(__name__)


@dataclass
class LLMReply:
    content: str | None
    tool_calls: list[dict] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def assistant_message(self) -> dict:
        msg: dict[str, Any] = {"role": "assistant", "content": self.content}
        if self.tool_calls:
            msg["tool_calls"] = self.tool_calls
        return msg


class LLMProvider:
    def __init__(self, settings: Settings | None = None):
        self.s = settings or get_settings()
        self.client = openai.OpenAI(
            base_url=self.s.LLM_BASE_URL,
            api_key=self.s.LLM_API_KEY,
            timeout=self.s.LLM_TIMEOUT_SECONDS,
            max_retries=self.s.LLM_MAX_RETRIES,
        )
        log.info("LLM provider: model=%s base_url=%s prompt=%s", self.s.LLM_MODEL, self.s.LLM_BASE_URL,
                 self.s.PROMPT_VERSION)

    # ---- plain / tool-calling chat -------------------------------------------------
    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> LLMReply:
        kwargs: dict[str, Any] = dict(model=self.s.LLM_MODEL, messages=messages,
                                      temperature=self.s.LLM_TEMPERATURE)
        if tools:
            kwargs["tools"] = tools
        resp = self._call(lambda: self.client.chat.completions.create(**kwargs))
        return self._to_reply(resp)

    def stream_chat(self, messages: list[dict]):
        """Yield text pieces as the model writes them."""
        try:
            stream = self.client.chat.completions.create(
                model=self.s.LLM_MODEL, messages=messages, temperature=self.s.LLM_TEMPERATURE, stream=True)
            for part in stream:
                if part.choices and part.choices[0].delta.content:
                    yield part.choices[0].delta.content
        except openai.OpenAIError as exc:
            raise LLMError("The assistant is busy right now. Please try again in a moment.") from exc

    # ---- structured output (a form the model must fill) -----------------------------
    def parse(self, messages: list[dict], form: type[BaseModel]) -> tuple[BaseModel, LLMReply]:
        schema = {"type": "json_schema",
                  "json_schema": {"name": form.__name__, "schema": form.model_json_schema(), "strict": True}}
        resp = self._call(lambda: self.client.chat.completions.create(
            model=self.s.LLM_MODEL, messages=messages, temperature=self.s.LLM_TEMPERATURE,
            response_format=schema))
        reply = self._to_reply(resp)
        try:
            return form.model_validate_json(reply.content or ""), reply
        except ValidationError as exc:  # never garbage: a clean 503
            log.warning("model reply did not fit the form: %s", exc.error_count())
            raise LLMError("The assistant could not prepare a valid answer. Please try again.") from exc

    # ---- internals -------------------------------------------------------------------
    def _call(self, fn):
        started = time.perf_counter()
        try:
            return fn()
        except openai.OpenAIError as exc:
            log.error("LLM call failed: %s", type(exc).__name__)
            raise LLMError("The assistant is busy right now. Please try again in a moment.") from exc
        finally:
            log.debug("LLM call took %.1fs", time.perf_counter() - started)

    def _to_reply(self, resp) -> LLMReply:
        choice = resp.choices[0].message
        calls = [{"id": c.id, "type": "function",
                  "function": {"name": c.function.name, "arguments": c.function.arguments}}
                 for c in (choice.tool_calls or [])]
        usage = getattr(resp, "usage", None)
        reply = LLMReply(choice.content, calls, getattr(usage, "prompt_tokens", 0) or 0,
                         getattr(usage, "completion_tokens", 0) or 0)
        log.info("LLM call done: model=%s tokens_in=%d tokens_out=%d tool_calls=%d", self.s.LLM_MODEL,
                 reply.prompt_tokens, reply.completion_tokens, len(calls))
        return reply
