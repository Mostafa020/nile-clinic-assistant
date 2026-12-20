"""Agent tools. A tool is a form: a name, a description, typed fields.

- The model only WRITES a request. Our code checks it, runs it, and sends back the result.
- Fields use the patient's words (a name, a weekday, a time); our code finds the ids.
- A mistake is a RESULT ({"error": ...}) with the valid choices, never a crash.
- Writing tools are marked writes=True: they never run before the patient says yes.
"""
import json
import re
from dataclasses import dataclass
from datetime import date, time, timedelta
from typing import Any, Callable

from pydantic import BaseModel, Field, ValidationError

from app.core.enums import Weekday
from app.core.errors import AppError
from app.db.models import Doctor
from app.services.answer import number_evidence
from app.services.booking import BookingService
from app.services.search import SearchService

_AR_DAYS = {"الاثنين": "monday", "الإثنين": "monday", "الثلاثاء": "tuesday", "الأربعاء": "wednesday",
            "الاربعاء": "wednesday", "الخميس": "thursday", "الجمعة": "friday", "السبت": "saturday",
            "الأحد": "sunday", "الاحد": "sunday"}
_AR_SPEC = {"جلدية": "dermatology", "أطفال": "pediatrics", "اطفال": "pediatrics", "أسنان": "dentistry",
            "اسنان": "dentistry", "باطنة": "internal medicine", "عظام": "orthopedics"}


# --------------------------------------------------------------------------- argument forms
class SearchArgs(BaseModel):
    question: str = Field(description="The patient's question about the clinic, in their own words.")


class ListDoctorsArgs(BaseModel):
    pass


class AvailabilityArgs(BaseModel):
    doctor: str = Field(description="Doctor's name or specialty in the patient's own words, e.g. 'Mona', 'dermatology', 'أطفال'.")
    day: str | None = Field(None, description="One value: a weekday like 'sunday', or a date like 2026-12-20. Omit for the next free times.")


class BookArgs(BaseModel):
    doctor: str = Field(description="Doctor's name or specialty, as the patient said it.")
    day: str = Field(description="One value: a weekday like 'sunday', or a date YYYY-MM-DD.")
    time: str = Field(description="Time as HH:MM, 24-hour, e.g. 18:00. 8 pm is 20:00.")
    patient_name: str
    phone: str = Field(description="Egyptian mobile number, 11 digits, e.g. 01012345678.")


class GetArgs(BaseModel):
    reference: str = Field(description="Booking reference like NFC-21C88D.")
    phone: str


class CancelOrRescheduleArgs(BaseModel):
    reference: str
    phone: str
    action: str = Field(description="'cancel' or 'reschedule'.")
    new_day: str | None = Field(None, description="For reschedule: weekday or date.")
    new_time: str | None = Field(None, description="For reschedule: HH:MM, 24-hour.")


@dataclass
class Tool:
    name: str
    description: str
    args: type[BaseModel]
    writes: bool = False

    def schema(self) -> dict:
        return {"type": "function", "function": {"name": self.name, "description": self.description,
                                                   "parameters": self.args.model_json_schema()}}


TOOLS: dict[str, Tool] = {t.name: t for t in [
    Tool("search_clinic_docs", "Search the clinic's own documents (prices, hours, insurance, preparation, location, policies). "
                                "Use for any question about the clinic.", SearchArgs),
    Tool("list_doctors", "List the clinic's doctors with specialty and visit fee.", ListDoctorsArgs),
    Tool("check_availability", "Free appointment times of one doctor, optionally for one day.", AvailabilityArgs),
    Tool("book_appointment", "Propose booking an appointment. Needs doctor, day, time, patient name and phone. "
                             "The patient must confirm before anything is saved.", BookArgs, writes=True),
    Tool("get_appointment", "Look up a booking by reference and phone.", GetArgs),
    Tool("cancel_or_reschedule", "Propose cancelling or moving a booking. The patient must confirm first.",
         CancelOrRescheduleArgs, writes=True),
]}


def tool_schemas() -> list[dict]:
    return [t.schema() for t in TOOLS.values()]


# --------------------------------------------------------------------------- helpers
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.strip().lower())


def resolve_doctor(doctors: list[Doctor], text: str) -> Doctor | dict:
    q = _norm(text)
    q = _AR_SPEC.get(q.replace("ال", "", 1) if q.startswith("ال") else q, q)
    hits = [d for d in doctors if q and (q in _norm(d.name) or q in _norm(d.name_ar) or q in _norm(d.specialty)
                                         or q in _norm(d.specialty_ar))]
    if len(hits) == 1:
        return hits[0]
    names = [f"{d.name} ({d.specialty})" for d in doctors]
    if not hits:
        return {"error": f"No doctor matches '{text}'.", "doctors": names}
    return {"error": f"'{text}' matches more than one doctor. Ask the patient which one.", "doctors": [f"{d.name} ({d.specialty})" for d in hits]}


def resolve_day(text: str, today: date | None = None) -> date | list[date] | dict:
    """A weekday -> the next dates with that weekday; an ISO date -> that date."""
    today = today or date.today()
    t = _norm(text)
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        try:
            d = date.fromisoformat(t)
        except ValueError:
            return {"error": f"'{text}' is not a valid date. Use YYYY-MM-DD or a weekday."}
        return d
    t = _AR_DAYS.get(t.replace("يوم ", ""), t)
    try:
        wd = Weekday(t)
    except ValueError:
        return {"error": f"'{text}' is not a weekday or a date. Use e.g. 'sunday' or 2026-12-20.",
                "weekdays": [w.value for w in Weekday]}
    return [today + timedelta(days=i) for i in range(0, 15) if Weekday.from_date(today + timedelta(days=i)) is wd]


def parse_time(text: str) -> time | dict:
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", text.strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return {"error": f"'{text}' is not a time. Use HH:MM, 24-hour, e.g. 18:00."}
    return time(int(m.group(1)), int(m.group(2)))


# --------------------------------------------------------------------------- the executor
class ToolRunner:
    """Runs tools. Reads run freely; writes run only through `execute_write` after the patient's yes."""

    def __init__(self, booking: BookingService, search: SearchService):
        self.booking, self.search = booking, search

    def parse(self, name: str, raw_args: str) -> tuple[Tool, BaseModel] | dict:
        tool = TOOLS.get(name)
        if not tool:
            return {"error": f"Unknown tool '{name}'.", "tools": list(TOOLS)}
        try:
            return tool, tool.args.model_validate(json.loads(raw_args or "{}"))
        except (json.JSONDecodeError, ValidationError) as exc:
            msg = "; ".join(f"{'.'.join(map(str, e['loc']))}: {e['msg']}" for e in exc.errors()) \
                if isinstance(exc, ValidationError) else "arguments are not valid JSON"
            return {"error": f"Bad arguments for {name}: {msg}"}

    def run_read(self, tool: Tool, a: BaseModel) -> dict:
        try:
            result = self._read(tool.name, a)
        except AppError as exc:
            result = {"error": exc.message}
        finally:
            self.booking.db.rollback()  # one tool call = one unit of work: end the read transaction
        return result

    # ---- reads
    def _read(self, name: str, a: Any) -> dict:
        if name == "search_clinic_docs":
            found = self.search.search(a.question, limit=4)
            if not found.found:
                return {"found": False, "message": "Nothing in the clinic's documents answers this."}
            return {"found": True, "evidence": number_evidence(found.hits)}
        if name == "list_doctors":
            return {"doctors": [{"name": d.name, "name_ar": d.name_ar, "specialty": d.specialty,
                                 "fee_egp": d.fee_egp} for d in self.booking.list_doctors()]}
        if name == "check_availability":
            doc = resolve_doctor(self.booking.list_doctors(), a.doctor)
            if isinstance(doc, dict):
                return doc
            slots = self.booking.free_slots(doc.id)
            if a.day:
                days = resolve_day(a.day)
                if isinstance(days, dict):
                    return days
                wanted = {days} if isinstance(days, date) else set(days)
                slots = [s for s in slots if s.day in wanted]
            grouped: dict[date, list[str]] = {}
            for s in slots:
                grouped.setdefault(s.day, []).append(s.start_time.strftime("%H:%M"))
            return {"doctor": doc.name, "free": [{"date": d.isoformat(), "weekday": Weekday.from_date(d).value,
                                                   "times": t} for d, t in list(grouped.items())[:6]]}
        if name == "get_appointment":
            appt = self.booking.get(a.reference, a.phone)
            return self._appt_dict(appt)
        raise ValueError(name)

    @staticmethod
    def _appt_dict(appt) -> dict:
        return {"reference": appt.reference, "status": appt.status, "doctor": appt.slot.doctor.name,
                "date": appt.slot.day.isoformat(), "time": appt.slot.start_time.strftime("%H:%M"),
                "patient_name": appt.patient_name}

    # ---- writes: first PREPARE (validate + read from the database), later EXECUTE
    def prepare_write(self, tool: Tool, a: BaseModel) -> dict:
        """Validate a write and return {args, card} with exact values read from the database. Changes nothing."""
        try:
            if tool.name == "book_appointment":
                return self._prepare_book(a)  # type: ignore[arg-type]
            return self._prepare_cancel(a)  # type: ignore[arg-type]
        except AppError as exc:
            return {"error": exc.message}
        finally:
            self.booking.db.rollback()

    def _prepare_book(self, a: BookArgs) -> dict:
        doc = resolve_doctor(self.booking.list_doctors(), a.doctor)
        if isinstance(doc, dict):
            return doc
        t = parse_time(a.time)
        if isinstance(t, dict):
            return t
        if not re.fullmatch(r"01\d{9}", a.phone.strip()):
            return {"error": "The phone must be an Egyptian mobile number of 11 digits, like 01012345678."}
        days = resolve_day(a.day)
        if isinstance(days, dict):
            return days
        candidates = [days] if isinstance(days, date) else days
        free = {s.day for s in self.booking.free_slots(doc.id)}
        for d in candidates:
            slot = self.booking.find_slot(doc.id, d, t)
            if slot and d in free and slot.id in {s.id for s in self.booking.free_slots(doc.id, d)}:
                return {"args": {"slot_id": slot.id, "patient_name": a.patient_name.strip(), "phone": a.phone.strip()},
                        "card": {"kind": "book", "doctor": doc.name, "specialty": doc.specialty, "fee_egp": doc.fee_egp,
                                 "weekday": Weekday.from_date(d).value, "date": d.isoformat(),
                                 "time": t.strftime("%H:%M"), "patient_name": a.patient_name.strip()}}
        times = self._free_summary(doc)
        return {"error": f"{doc.name} has no free slot at {a.time} on '{a.day}'.", "free": times}

    def _free_summary(self, doc: Doctor) -> list[dict]:
        grouped: dict[date, list[str]] = {}
        for s in self.booking.free_slots(doc.id):
            grouped.setdefault(s.day, []).append(s.start_time.strftime("%H:%M"))
        return [{"date": d.isoformat(), "times": t} for d, t in list(grouped.items())[:5]]

    def _prepare_cancel(self, a: CancelOrRescheduleArgs) -> dict:
        appt = self.booking.get(a.reference, a.phone)
        base = {"reference": appt.reference, "doctor": appt.slot.doctor.name, "date": appt.slot.day.isoformat(),
                "time": appt.slot.start_time.strftime("%H:%M"), "patient_name": appt.patient_name}
        if a.action == "cancel":
            return {"args": {"action": "cancel", "reference": a.reference, "phone": a.phone},
                    "card": {"kind": "cancel", **base}}
        if a.action != "reschedule" or not a.new_day or not a.new_time:
            return {"error": "For 'reschedule' I need new_day and new_time. For 'cancel' no more details."}
        t = parse_time(a.new_time)
        days = resolve_day(a.new_day)
        if isinstance(t, dict):
            return t
        if isinstance(days, dict):
            return days
        doc_id = appt.slot.doctor_id
        for d in ([days] if isinstance(days, date) else days):
            slot = self.booking.find_slot(doc_id, d, t)
            if slot and slot.id in {s.id for s in self.booking.free_slots(doc_id, d)}:
                return {"args": {"action": "reschedule", "reference": a.reference, "phone": a.phone, "slot_id": slot.id},
                        "card": {"kind": "reschedule", **base, "new_date": d.isoformat(),
                                 "new_weekday": Weekday.from_date(d).value, "new_time": t.strftime("%H:%M")}}
        return {"error": f"No free slot at {a.new_time} on '{a.new_day}'.",
                "free": self._free_summary(appt.slot.doctor)}

    def execute_write(self, kind: str, args: dict, idempotency_key: str) -> dict:
        """Run an approved write. The key makes a repeated 'yes' harmless (exactly once)."""
        try:
            if kind == "book":
                appt, created = self.booking.book(args["slot_id"], args["patient_name"], args["phone"], idempotency_key)
                return {"ok": True, "created": created, **self._appt_dict(appt)}
            if args["action"] == "cancel":
                self.booking.cancel(args["reference"], args["phone"])
                return {"ok": True, "cancelled": args["reference"]}
            appt = self.booking.reschedule(args["reference"], args["phone"], args["slot_id"])
            return {"ok": True, **self._appt_dict(appt)}
        except AppError as exc:
            return {"ok": False, "error": exc.message}
