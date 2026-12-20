"""Booking rules. Safe under a rush, a retry and a crash.

- one transaction per change; the slot's row is LOCKED before we look (no double booking)
- an Idempotency-Key makes a retried POST return the same booking
- reschedule is ONE transaction: nothing half happens
"""
import logging
from datetime import date, time

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError
from app.db.models import Appointment, Doctor, TimeSlot
from app.repositories.clinic import AppointmentRepository, DoctorRepository, SlotRepository

log = logging.getLogger(__name__)


class BookingService:
    def __init__(self, db: Session):
        self.db = db
        self.doctors = DoctorRepository(db)
        self.slots = SlotRepository(db)
        self.appts = AppointmentRepository(db)

    def _end_read(self) -> None:
        """A read leaves a transaction open (autobegin). End it before a write wants its own."""
        if self.db.in_transaction():
            self.db.commit()

    # ------------------------------------------------------------------ reads
    def list_doctors(self) -> list[Doctor]:
        return self.doctors.list_all()

    def free_slots(self, doctor_id: int, day: date | None = None) -> list[TimeSlot]:
        if not self.doctors.get(doctor_id):
            raise NotFoundError("Doctor not found.")
        return self.slots.free_slots(doctor_id, day=day, from_day=date.today())

    def get(self, reference: str, phone: str) -> Appointment:
        appt = self.appts.get_by_reference(reference)
        if not appt or appt.phone != phone:      # same answer for 'no such booking' and 'not yours'
            raise NotFoundError("Appointment not found.")
        return appt

    # ------------------------------------------------------------------ writes
    def book(self, slot_id: int, patient_name: str, phone: str, idempotency_key: str | None = None) -> tuple[Appointment, bool]:
        """Returns (appointment, created). created=False means a retry got the same booking back."""
        self._end_read()
        try:
            with self.db.begin():
                if idempotency_key:
                    again = self.appts.get_by_key(idempotency_key)
                    if again:
                        return again, False
                slot = self.slots.get_locked(slot_id)          # hold the page, then look
                if not slot:
                    raise NotFoundError("Time slot not found.")
                if self.appts.booked_for_slot(slot.id):
                    raise ConflictError("This time was just taken. Please choose another time.")
                appt = self.appts.add(Appointment(
                    reference=self.appts.new_reference(), slot_id=slot.id, patient_name=patient_name,
                    phone=phone, status="booked", idempotency_key=idempotency_key))
                reference = appt.reference
        except IntegrityError:
            # two copies of the same key arriving together: the UNIQUE column let only one in
            self.db.rollback()
            if idempotency_key:
                again = self.appts.get_by_key(idempotency_key)
                if again:
                    return again, False
            raise ConflictError("This time was just taken. Please choose another time.") from None
        log.info("appointment booked: %s", reference)
        return self.appts.get_by_reference(reference), True    # type: ignore[return-value]

    def cancel(self, reference: str, phone: str) -> None:
        """Idempotent on purpose: cancelling a cancelled booking is fine (204 again)."""
        appt = self.get(reference, phone)
        if appt.status == "cancelled":
            self._end_read()
            return
        self._end_read()
        with self.db.begin():
            row = self.appts.get_by_reference(reference)
            if row:
                row.status = "cancelled"
        log.info("appointment cancelled: %s", reference)

    def reschedule(self, reference: str, phone: str, new_slot_id: int) -> Appointment:
        """Move a booking: ONE transaction. If the new slot is taken, the old booking stays."""
        self.get(reference, phone)
        self._end_read()
        with self.db.begin():
            slot = self.slots.get_locked(new_slot_id)
            if not slot:
                raise NotFoundError("Time slot not found.")
            taken = self.appts.booked_for_slot(slot.id)
            appt = self.appts.get_by_reference(reference)
            if taken and (not appt or taken.id != appt.id):
                raise ConflictError("That time is taken. Your current booking was not changed.")
            if appt:
                appt.slot_id = slot.id
                appt.status = "booked"
        log.info("appointment moved: %s", reference)
        return self.appts.get_by_reference(reference)  # type: ignore[return-value]

    # ------------------------------------------------------------------ helpers for the agent
    def find_slot(self, doctor_id: int, day: date, start: time) -> TimeSlot | None:
        return self.slots.find(doctor_id, day, start)
