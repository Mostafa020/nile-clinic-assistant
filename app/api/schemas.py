"""The API contract: every input, output and error has a shape."""
import uuid
from datetime import date, datetime, time

from pydantic import BaseModel, ConfigDict, Field


class ErrorOut(BaseModel):
    code: str
    message: str
    details: list = []


class DoctorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    name_ar: str
    specialty: str
    specialty_ar: str
    fee_egp: int


class SlotOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    day: date
    start_time: time


class AppointmentCreate(BaseModel):
    slot_id: int = Field(gt=0)
    patient_name: str = Field(min_length=2, max_length=100)
    phone: str = Field(pattern=r"^01\d{9}$", description="Egyptian mobile, 11 digits")


class AppointmentReschedule(BaseModel):
    new_slot_id: int = Field(gt=0)


class AppointmentOut(BaseModel):
    reference: str
    status: str
    doctor: str
    day: date
    start_time: time
    patient_name: str


class SourceOut(BaseModel):
    number: int
    document: str
    section: str | None = None
    page: int | None = None


class AnswerIn(BaseModel):
    question: str = Field(min_length=2, max_length=500)


class AnswerOut(BaseModel):
    answer: str
    answered: bool
    sources: list[SourceOut]


class HitOut(BaseModel):
    chunk_id: int
    document: str
    section: str | None
    page: int | None
    text: str
    score: float


class SearchOut(BaseModel):
    found: bool
    results: list[HitOut]


class DocumentOut(BaseModel):
    id: uuid.UUID
    name: str
    type: str
    chunks: int
    uploaded_at: datetime
    warnings: list[str] = []


class ChatIn(BaseModel):
    conversation_id: uuid.UUID | None = None
    message: str = Field(min_length=1, max_length=1000)


class ChatOut(BaseModel):
    conversation_id: uuid.UUID
    reply: str
    needs_confirmation: bool = False
