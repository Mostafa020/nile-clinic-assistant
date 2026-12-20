"""a change in two steps must not stop in the middle.
Moving a booking into a TAKEN slot must leave the old booking untouched (one transaction).

    python -m labs.crash
"""
from labs._client import client


def main() -> None:
    with client() as c:
        slots = c.get("/doctors/3/slots").json()
        a, b = slots[0]["id"], slots[1]["id"]
        mine = c.post("/appointments", json={"slot_id": a, "patient_name": "Ahmed Ali", "phone": "01022223333"}).json()
        c.post("/appointments", json={"slot_id": b, "patient_name": "Someone Else", "phone": "01044445555"})
        r = c.put(f"/appointments/{mine['reference']}", json={"new_slot_id": b}, headers={"X-Phone": "01022223333"})
        print("reschedule into a taken slot ->", r.status_code, r.json().get("code"))
        after = c.get(f"/appointments/{mine['reference']}", headers={"X-Phone": "01022223333"}).json()
        print("Ahmed still has:", after["status"], after["day"], after["start_time"], "(expected: booked, original slot)")


if __name__ == "__main__":
    main()
