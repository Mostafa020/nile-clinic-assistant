import json
import logging
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Header, Query, Response, UploadFile
from fastapi.responses import StreamingResponse

from app.api import schemas as sc
from app.api.deps import answer_service, booking_service, document_service, get_llm, search_service
from app.core.config import get_settings
from app.core.enums import EventType
from app.core.errors import AppError, ConflictError
from app.db.models import Appointment
from app.db.session import new_session
from app.providers.embeddings import get_embedder
from app.providers.reranker import get_reranker
from app.services.agent import AgentService
from app.services.answer import AnswerService
from app.services.booking import BookingService
from app.services.documents import DocumentService
from app.services.search import SearchService
from app.services.tools import ToolRunner

log = logging.getLogger(__name__)
router = APIRouter()
_ERRORS = {404: {"model": sc.ErrorOut}, 409: {"model": sc.ErrorOut}, 422: {"model": sc.ErrorOut}}


def _appt_out(a: Appointment) -> sc.AppointmentOut:
    return sc.AppointmentOut(reference=a.reference, status=a.status, doctor=a.slot.doctor.name, day=a.slot.day,
                             start_time=a.slot.start_time, patient_name=a.patient_name)


@router.get("/health", tags=["system"])
def health():
    return {"status": "ok"}


# ------------------------------------------------------------------ doctors & booking
@router.get("/doctors", response_model=list[sc.DoctorOut], tags=["booking"])
def list_doctors(svc: BookingService = Depends(booking_service)):
    return svc.list_doctors()


@router.get("/doctors/{doctor_id}/slots", response_model=list[sc.SlotOut], responses=_ERRORS, tags=["booking"])
def doctor_slots(doctor_id: int, day: date | None = None, svc: BookingService = Depends(booking_service)):
    return svc.free_slots(doctor_id, day)


@router.post("/appointments", status_code=201, response_model=sc.AppointmentOut, responses=_ERRORS, tags=["booking"])
def book(body: sc.AppointmentCreate, response: Response,
         idempotency_key: str | None = Header(None, max_length=64),
         svc: BookingService = Depends(booking_service)):
    appt, created = svc.book(body.slot_id, body.patient_name, body.phone, idempotency_key)
    if not created:
        response.status_code = 200  # a retry gets the SAME booking back
    return _appt_out(appt)


@router.get("/appointments/{reference}", response_model=sc.AppointmentOut, responses=_ERRORS, tags=["booking"])
def get_appointment(reference: str, x_phone: str = Header(..., pattern=r"^01\d{9}$"),
                    svc: BookingService = Depends(booking_service)):
    return _appt_out(svc.get(reference, x_phone))


@router.put("/appointments/{reference}", response_model=sc.AppointmentOut, responses=_ERRORS, tags=["booking"])
def reschedule(reference: str, body: sc.AppointmentReschedule, x_phone: str = Header(..., pattern=r"^01\d{9}$"),
               svc: BookingService = Depends(booking_service)):
    return _appt_out(svc.reschedule(reference, x_phone, body.new_slot_id))


@router.delete("/appointments/{reference}", status_code=204, responses=_ERRORS, tags=["booking"])
def cancel(reference: str, x_phone: str = Header(..., pattern=r"^01\d{9}$"),
           svc: BookingService = Depends(booking_service)):
    svc.cancel(reference, x_phone)
    return Response(status_code=204)


# ------------------------------------------------------------------ documents
@router.post("/documents", status_code=201, response_model=sc.DocumentOut, tags=["documents"])
def upload_document(response: Response, file: UploadFile = File(...), svc: DocumentService = Depends(document_service)):
    data = file.file.read()
    res = svc.upload(file.filename or "upload", data)
    if not res.created:
        response.status_code = 200  # the same file again returns the same document
    d = res.document
    return sc.DocumentOut(id=d.id, name=d.name, type=d.type, chunks=res.chunk_count, uploaded_at=d.uploaded_at,
                          warnings=res.warnings)


@router.get("/documents", response_model=list[sc.DocumentOut], tags=["documents"])
def list_documents(svc: DocumentService = Depends(document_service)):
    return [sc.DocumentOut(id=d.id, name=d.name, type=d.type, chunks=n, uploaded_at=d.uploaded_at)
            for d, n in svc.repo.list_all()]


@router.delete("/documents/{doc_id}", status_code=204, tags=["documents"])
def delete_document(doc_id: uuid.UUID, svc: DocumentService = Depends(document_service)):
    svc.delete(doc_id)
    return Response(status_code=204)


# ------------------------------------------------------------------ search & answers
@router.get("/search", response_model=sc.SearchOut, tags=["search"])
def search(q: str = Query(..., min_length=2, max_length=300), limit: int = Query(5, ge=1, le=10),
           svc: SearchService = Depends(search_service)):
    res = svc.search(q, limit=limit)
    return sc.SearchOut(found=res.found, results=[sc.HitOut(chunk_id=h.chunk_id, document=h.document, section=h.section,
                                                            page=h.page, text=h.text, score=h.score) for h in res.hits])


@router.post("/answer", response_model=sc.AnswerOut, tags=["search"])
def answer(body: sc.AnswerIn, svc: AnswerService = Depends(answer_service)):
    res = svc.answer(body.question)
    return sc.AnswerOut(answer=res.answer, answered=res.answered,
                        sources=[sc.SourceOut(number=s.number, document=s.document, section=s.section, page=s.page)
                                 for s in res.sources])


# ------------------------------------------------------------------ the agent
def _event_stream(body: sc.ChatIn):
    """Open our own sessions here: the stream outlives the request's dependencies."""
    s = get_settings()
    clinic_db, memory_db = new_session(), new_session()   # two units of work with different lifetimes
    try:
        runner = ToolRunner(BookingService(clinic_db), SearchService(clinic_db, s, get_embedder(), get_reranker()))
        agent = AgentService(get_llm(), runner, memory_db, s)
        for ev in agent.run(body.conversation_id, body.message):
            yield ev
    except AppError as exc:                                 # errors after the 200: the LAST event
        memory_db.rollback()
        yield _Err(exc)
    except Exception:  # noqa: BLE001
        log.exception("agent crashed")
        memory_db.rollback()
        yield _Err(AppError("Something went wrong. Please try again."))
    finally:
        clinic_db.close()
        memory_db.close()


class _Err:
    def __init__(self, exc: AppError):
        self.type, self.data = EventType.ERROR, exc.to_dict()


@router.post("/chat/stream", tags=["agent"])
def chat_stream(body: sc.ChatIn):
    def sse():
        for ev in _event_stream(body):
            yield f"event: {ev.type.value}\ndata: {json.dumps(ev.data, ensure_ascii=False)}\n\n"
    return StreamingResponse(sse(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.post("/chat", response_model=sc.ChatOut, tags=["agent"])
def chat(body: sc.ChatIn):
    """Plain `def` on purpose: our LLM client is synchronous, so FastAPI runs this in a worker thread."""
    reply, conv_id, confirm = [], None, False
    for ev in _event_stream(body):
        if ev.type is EventType.TOKEN:
            reply.append(ev.data["text"])
        elif ev.type is EventType.CONFIRM:
            confirm = True
        elif ev.type is EventType.ERROR:
            raise _to_error(ev.data)
        elif ev.type is EventType.DONE:
            conv_id = uuid.UUID(ev.data["conversation_id"])
    return sc.ChatOut(conversation_id=conv_id, reply="".join(reply), needs_confirmation=confirm)  # type: ignore[arg-type]


def _to_error(data: dict) -> AppError:
    from app.core.errors import LLMError
    return LLMError(data["message"]) if data["code"] == "llm_unavailable" else AppError(data["message"])
