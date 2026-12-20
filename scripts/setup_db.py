"""Create tables, doctors and the next N days of slots. Safe to run twice (idempotent).

    python -m scripts.setup_db
"""
import json
import logging
from datetime import date, time, timedelta

from sqlalchemy import select, text

from app.core.config import get_settings
from app.core.enums import Weekday
from app.core.logging import setup_logging
from app.db.models import Base, Doctor, TimeSlot
from app.db.session import get_engine, new_session, wait_for_database

log = logging.getLogger("setup_db")


def main() -> None:
    s = get_settings()
    setup_logging(s.LOG_LEVEL)
    wait_for_database()
    engine = get_engine()
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)  # only creates the tables that are missing

    doctors = json.loads(s.DOCTORS_FILE.read_text(encoding="utf-8"))
    added_doctors = added_slots = 0
    with new_session() as session, session.begin():
        today = date.today()
        for d in doctors:
            if session.get(Doctor, d["id"]) is None:
                session.add(Doctor(id=d["id"], name=d["name"], name_ar=d["name_ar"], specialty=d["specialty"],
                                   specialty_ar=d["specialty_ar"], fee_egp=d["fee_egp"]))
                added_doctors += 1
        session.flush()
        for d in doctors:
            for offset in range(s.SLOT_DAYS_AHEAD + 1):
                day = today + timedelta(days=offset)
                for hhmm in d["schedule"].get(Weekday.from_date(day).value, []):
                    h, m = map(int, hhmm.split(":"))
                    exists = session.scalar(select(TimeSlot.id).where(
                        TimeSlot.doctor_id == d["id"], TimeSlot.day == day, TimeSlot.start_time == time(h, m)))
                    if exists is None:
                        session.add(TimeSlot(doctor_id=d["id"], day=day, start_time=time(h, m)))
                        added_slots += 1
    log.info("setup done: +%d doctors, +%d slots", added_doctors, added_slots)


if __name__ == "__main__":
    main()
