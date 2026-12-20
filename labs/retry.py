"""the same request twice. With an Idempotency-Key every retry gets the SAME booking.

    python -m labs.retry
"""
import uuid

from labs._client import client, first_free_slot


def main() -> None:
    with client() as c:
        slot = first_free_slot(c, 2)
        body = {"slot_id": slot, "patient_name": "Retry Patient", "phone": "01011112222"}
        key = uuid.uuid4().hex
        refs = set()
        for n in range(5):    # a double click, five times
            r = c.post("/appointments", json=body, headers={"Idempotency-Key": key})
            print(n + 1, r.status_code, r.json().get("reference"))
            refs.add(r.json().get("reference"))
        print("distinct bookings:", len(refs), "(expected 1)")


if __name__ == "__main__":
    main()
