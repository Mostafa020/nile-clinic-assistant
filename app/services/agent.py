"""The clinic agent.

The model picks the tool. Our code checks it, runs it, and asks the patient before any change.

  * a hand-written loop (~20 lines of real logic) with a FUSE: max steps and a token budget (AD-6)
  * memory = the whole message list, saved in PostgreSQL (the model has no memory of its own)
  * reads run freely; WRITES become a pending action + a confirmation card from the database
  * "yes" is decided by OUR code, and the write runs exactly once (pending id = idempotency key)
  * the loop yields EVENTS (status, token, sources, confirm, changed, done, error) for streaming
"""
import logging
import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.enums import EventType, Role
from app.core.text import is_arabic
from app.prompts import load_prompt
from app.providers.llm import LLMProvider
from app.repositories.chat import ConversationRepository
from app.services.tools import ToolRunner, tool_schemas

log = logging.getLogger(__name__)

_YES = re.compile(r"^\s*(yes|y|yeah|yep|ok|okay|sure|confirm|go ahead|please do|نعم|ايوه|أيوه|ايوا|اه|آه|تمام|موافق|أكد|اكد|ماشي)\b", re.I)

_STATUS = {
    "search_clinic_docs": ("Searching the clinic's documents…", "أبحث في مستندات العيادة…"),
    "list_doctors": ("Looking up the doctors…", "أبحث عن الأطباء…"),
    "check_availability": ("Looking up free times…", "أبحث عن المواعيد المتاحة…"),
    "get_appointment": ("Looking up your booking…", "أبحث عن حجزك…"),
    "book_appointment": ("Preparing your booking…", "أجهز الحجز…"),
    "cancel_or_reschedule": ("Preparing the change…", "أجهز التعديل…"),
}
_FALLBACK = ("Sorry, I could not finish that. Please try again or ask reception.",
             "عذرا، لم أستطع إكمال الطلب. حاول مرة أخرى أو اسأل الاستقبال.")


@dataclass
class Event:
    type: EventType
    data: dict = field(default_factory=dict)


def is_yes(text: str) -> bool:
    return bool(_YES.match(text))


def _pair(arabic: bool, en: str, ar: str) -> str:
    return ar if arabic else en


def render_card(card: dict, arabic: bool) -> str:
    """The confirmation words are OURS, built from database values: the model cannot describe one thing and book another."""
    k = card["kind"]
    if k == "book":
        return _pair(arabic,
            f"Please confirm: book {card['doctor']} ({card['specialty']}) on {card['weekday'].title()} {card['date']} at "
            f"{card['time']} for {card['patient_name']}. Visit fee: {card['fee_egp']} EGP. Reply \"yes\" to confirm.",
            f"من فضلك أكد: حجز {card['doctor']} ({card['specialty']}) يوم {card['weekday']} {card['date']} الساعة "
            f"{card['time']} باسم {card['patient_name']}. سعر الكشف: {card['fee_egp']} جنيه. اكتب \"نعم\" للتأكيد.")
    if k == "cancel":
        return _pair(arabic,
            f"Please confirm: cancel booking {card['reference']} with {card['doctor']} on {card['date']} at {card['time']}. Reply \"yes\" to confirm.",
            f"من فضلك أكد: إلغاء الحجز {card['reference']} مع {card['doctor']} يوم {card['date']} الساعة {card['time']}. اكتب \"نعم\" للتأكيد.")
    return _pair(arabic,
        f"Please confirm: move booking {card['reference']} with {card['doctor']} from {card['date']} {card['time']} to "
        f"{card['new_weekday'].title()} {card['new_date']} at {card['new_time']}. Reply \"yes\" to confirm.",
        f"من فضلك أكد: نقل الحجز {card['reference']} مع {card['doctor']} من {card['date']} {card['time']} إلى "
        f"{card['new_date']} الساعة {card['new_time']}. اكتب \"نعم\" للتأكيد.")


def render_result(kind: str, result: dict, arabic: bool) -> str:
    if not result.get("ok"):
        return _pair(arabic, f"I could not do it: {result.get('error')} Nothing was changed.",
                     f"لم أستطع تنفيذ الطلب: {result.get('error')} لم يتم تغيير أي شيء.")
    if "cancelled" in result:
        return _pair(arabic, f"Done. Booking {result['cancelled']} is cancelled.", f"تم. تم إلغاء الحجز {result['cancelled']}.")
    return _pair(arabic,
        f"Done. Booked: {result['doctor']} on {result['date']} at {result['time']}. Reference: {result['reference']}.",
        f"تم. الحجز مؤكد: {result['doctor']} يوم {result['date']} الساعة {result['time']}. رقم الحجز: {result['reference']}.")


class AgentService:
    def __init__(self, llm: LLMProvider, runner: ToolRunner, memory_db: Session, settings: Settings):
        self.llm, self.runner, self.mem, self.s = llm, runner, memory_db, settings
        self.convs = ConversationRepository(memory_db)

    # ------------------------------------------------------------------ one patient message
    def run(self, conversation_id: uuid.UUID | None, text: str) -> Iterator[Event]:
        arabic = is_arabic(text)
        conv = self.convs.get_or_create(conversation_id)
        history = self.convs.last_messages(conv.id, self.s.HISTORY_WINDOW)
        new: list[dict] = [{"role": Role.USER.value, "content": text}]
        pending = conv.pending_action

        # ---- a write is waiting for the patient's answer
        if pending and is_yes(text):
            yield Event(EventType.STATUS, {"text": _pair(arabic, "Saving…", "جارٍ الحفظ…")})
            result = self.runner.execute_write(pending["kind"], pending["args"], idempotency_key=pending["id"])
            conv.pending_action = None                       # a second "yes" finds nothing pending
            reply = render_result(pending["kind"], result, arabic)
            new.append({"role": Role.ASSISTANT.value, "content": reply})
            yield Event(EventType.CHANGED, result)
            yield from self._speak(reply)
            yield from self._finish(conv.id, new)
            return
        if pending:                                          # anything but a yes drops the pending action
            conv.pending_action = None

        messages = [{"role": "system", "content": load_prompt("agent", self.s.PROMPT_VERSION, "system.txt").substitute()}]
        messages += [self._to_dict(m) for m in history] + [new[0]]
        tokens = 0
        final: str | None = None

        for step in range(self.s.AGENT_MAX_STEPS):          # the fuse: never `while True`
            yield Event(EventType.STATUS, {"text": _pair(arabic, "Thinking…", "أفكر…")})
            reply = self.llm.chat(messages, tools=tool_schemas())
            tokens += reply.total_tokens
            if not reply.tool_calls:
                final = reply.content or ""
                break
            call_msgs: list[dict] = [reply.assistant_message()]
            proposal = None
            for call in reply.tool_calls:
                name, raw = call["function"]["name"], call["function"]["arguments"]
                yield Event(EventType.STATUS, {"text": _pair(arabic, *_STATUS.get(name, ("Working…", "جارٍ العمل…")))})
                parsed = self.runner.parse(name, raw)
                if isinstance(parsed, dict):                 # a mistake is a result, not a crash
                    result = parsed
                else:
                    tool, args = parsed
                    if tool.writes:
                        prep = self.runner.prepare_write(tool, args)
                        if "error" in prep:
                            result = prep
                        else:
                            proposal = {"id": uuid.uuid4().hex, "kind": prep["card"]["kind"], "args": prep["args"],
                                        "card": prep["card"]}
                            break
                    else:
                        result = self.runner.run_read(tool, args)
                        if name == "search_clinic_docs" and result.get("found"):
                            yield Event(EventType.SOURCES, {"evidence": result["evidence"]})
                call_msgs.append({"role": Role.TOOL.value, "tool_call_id": call["id"],
                                  "content": _json(result)})
            if proposal:                                     # ask the patient; change nothing yet
                conv.pending_action = proposal
                card_text = render_card(proposal["card"], arabic)
                new.append({"role": Role.ASSISTANT.value, "content": card_text})
                yield Event(EventType.CONFIRM, {"card": proposal["card"], "text": card_text})
                yield from self._speak(card_text)
                yield from self._finish(conv.id, new)
                return
            messages += call_msgs
            new += call_msgs
            if tokens > self.s.AGENT_TOKEN_BUDGET:
                log.warning("token budget exceeded: %d", tokens)
                break

        final = final if final is not None else _pair(arabic, *_FALLBACK)
        new.append({"role": Role.ASSISTANT.value, "content": final})
        log.info("agent turn done: tokens=%d", tokens)
        yield from self._speak(final)
        yield from self._finish(conv.id, new)

    # ------------------------------------------------------------------ helpers
    def _finish(self, conv_id: uuid.UUID, new: list[dict]) -> Iterator[Event]:
        for m in new:   # one commit per turn: never half a conversation
            self.convs.add_message(conv_id, m["role"], m.get("content"), m.get("tool_calls"), m.get("tool_call_id"))
        self.mem.commit()
        yield Event(EventType.DONE, {"conversation_id": str(conv_id)})

    @staticmethod
    def _speak(text: str) -> Iterator[Event]:
        words = text.split(" ")
        for i in range(0, len(words), 3):
            yield Event(EventType.TOKEN, {"text": " ".join(words[i:i + 3]) + (" " if i + 3 < len(words) else "")})

    @staticmethod
    def _to_dict(m) -> dict:
        d: dict = {"role": m.role, "content": m.content}
        if m.tool_calls:
            d["tool_calls"] = m.tool_calls
        if m.tool_call_id:
            d["tool_call_id"] = m.tool_call_id
        return d


def _json(obj: dict) -> str:
    import json
    return json.dumps(obj, ensure_ascii=False)
