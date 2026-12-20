"""Seven tables in three groups: knowledge, booking, chat.

Constraints live in the database so they hold for every writer: our API,
a script, or a teammate typing SQL.
"""
import uuid
from datetime import date, datetime, time

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    CheckConstraint, Computed, DateTime, ForeignKey, Index, String, Text,
    UniqueConstraint, func, text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBEDDING_DIM = 384  # multilingual-e5-small


class Base(DeclarativeBase):
    pass


# ---------------- KNOWLEDGE ----------------
class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (CheckConstraint("type in ('pdf','txt','md')", name="document_type"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(255))            # uploader's name: shown, never a path
    stored_name: Mapped[str] = mapped_column(String(64))      # OUR name on disk (uuid)
    type: Mapped[str] = mapped_column(String(8))
    sha256: Mapped[str] = mapped_column(String(64), unique=True)  # the file's fingerprint = idempotency key
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    chunks: Mapped[list["Chunk"]] = relationship(back_populates="document", cascade="all, delete-orphan",
                                                  passive_deletes=True)


class Chunk(Base):
    __tablename__ = "chunks"
    __table_args__ = (
        Index("chunks_embedding_hnsw", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
        Index("chunks_tsv_gin", "tsv", postgresql_using="gin"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"))
    position: Mapped[int]
    text: Mapped[str] = mapped_column(Text)
    page: Mapped[int | None]
    section: Mapped[str | None] = mapped_column(String(255))
    embedding = mapped_column(Vector(EMBEDDING_DIM), nullable=True)
    # English + simple word lists joined; filled automatically by PostgreSQL.
    tsv = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', text) || to_tsvector('simple', text)", persisted=True),
    )

    document: Mapped[Document] = relationship(back_populates="chunks")


# ---------------- BOOKING ----------------
class Doctor(Base):
    __tablename__ = "doctors"
    __table_args__ = (CheckConstraint("fee_egp > 0", name="fee_positive"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    name_ar: Mapped[str] = mapped_column(String(100))
    specialty: Mapped[str] = mapped_column(String(50))
    specialty_ar: Mapped[str] = mapped_column(String(50))
    fee_egp: Mapped[int]

    slots: Mapped[list["TimeSlot"]] = relationship(back_populates="doctor")


class TimeSlot(Base):
    __tablename__ = "time_slots"
    __table_args__ = (UniqueConstraint("doctor_id", "day", "start_time", name="one_slot_per_time"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    doctor_id: Mapped[int] = mapped_column(ForeignKey("doctors.id"))
    day: Mapped[date]
    start_time: Mapped[time]   # all times are the clinic's own (Cairo): no time zone stored

    doctor: Mapped[Doctor] = relationship(back_populates="slots")
    appointments: Mapped[list["Appointment"]] = relationship(back_populates="slot")


class Appointment(Base):
    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("status in ('booked','cancelled')", name="appointment_status"),
        # one BOOKED appointment per slot: a unique index that only counts booked rows
        Index("one_booking_per_slot", "slot_id", unique=True, postgresql_where=text("status = 'booked'")),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(16), unique=True)
    slot_id: Mapped[int] = mapped_column(ForeignKey("time_slots.id"))
    patient_name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(10), default="booked")
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True)  # safe retries
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    slot: Mapped[TimeSlot] = relationship(back_populates="appointments")


# ---------------- CHAT ----------------
class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    pending_action = mapped_column(JSONB, nullable=True)  # a write waiting for the patient's yes

    messages: Mapped[list["Message"]] = relationship(back_populates="conversation", order_by="Message.id")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (CheckConstraint("role in ('user','assistant','tool')", name="message_role"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    role: Mapped[str] = mapped_column(String(10))
    content: Mapped[str | None] = mapped_column(Text)
    tool_calls = mapped_column(JSONB, nullable=True)        # assistant -> tool requests
    tool_call_id: Mapped[str | None] = mapped_column(String(100))  # tool result -> the call it answers
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    conversation: Mapped[Conversation] = relationship(back_populates="messages")
