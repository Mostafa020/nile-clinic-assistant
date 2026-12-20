"""Repositories: the clinic's records clerk. Only this layer speaks SQL."""
import uuid
from datetime import date, time

from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session, joinedload

from app.db.models import Appointment, Doctor, TimeSlot


class DoctorRepository:
    def __init__(self, db: Session):
        self.db = db

    def list_all(self) -> list[Doctor]:
        return list(self.db.scalars(select(Doctor).order_by(Doctor.id)))

    def get(self, doctor_id: int) -> Doctor | None:
        return self.db.get(Doctor, doctor_id)


class SlotRepository:
    def __init__(self, db: Session):
        self.db = db

    def free_slots(self, doctor_id: int, day: date | None = None, from_day: date | None = None) -> list[TimeSlot]:
        """A slot is free when no BOOKED appointment points at it (LEFT OUTER JOIN)."""
        booked = and_(Appointment.slot_id == TimeSlot.id, Appointment.status == "booked")
        q = (select(TimeSlot).outerjoin(Appointment, booked)
             .where(TimeSlot.doctor_id == doctor_id, Appointment.id.is_(None))
             .order_by(TimeSlot.day, TimeSlot.start_time))
        if day:
            q = q.where(TimeSlot.day == day)
        if from_day:
            q = q.where(TimeSlot.day >= from_day)
        return list(self.db.scalars(q))

    def find(self, doctor_id: int, day: date, start: time) -> TimeSlot | None:
        return self.db.scalar(select(TimeSlot).where(
            TimeSlot.doctor_id == doctor_id, TimeSlot.day == day, TimeSlot.start_time == start))

    def get_locked(self, slot_id: int) -> TimeSlot | None:
        """Hold the page, then look: SELECT ... FOR UPDATE on this one row."""
        return self.db.scalar(select(TimeSlot).where(TimeSlot.id == slot_id).with_for_update())


class AppointmentRepository:
    def __init__(self, db: Session):
        self.db = db

    def _q(self):
        return select(Appointment).options(joinedload(Appointment.slot).joinedload(TimeSlot.doctor))

    def get_by_reference(self, reference: str) -> Appointment | None:
        return self.db.scalar(self._q().where(Appointment.reference == reference))

    def get_by_key(self, key: str) -> Appointment | None:
        return self.db.scalar(self._q().where(Appointment.idempotency_key == key))

    def booked_for_slot(self, slot_id: int) -> Appointment | None:
        return self.db.scalar(select(Appointment).where(
            Appointment.slot_id == slot_id, Appointment.status == "booked"))

    def add(self, appt: Appointment) -> Appointment:
        self.db.add(appt)
        self.db.flush()
        return appt

    @staticmethod
    def new_reference() -> str:
        return "NFC-" + uuid.uuid4().hex[:6].upper()
