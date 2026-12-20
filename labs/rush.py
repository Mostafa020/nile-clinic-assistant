"""twenty patients, one slot, the same moment.
Expected with the row lock: exactly ONE 201 and nineteen 409s, every run (never a 500).

    python -m labs.rush
"""
import collections
from concurrent.futures import ThreadPoolExecutor

from labs._client import client, first_free_slot


def one(slot_id: int, i: int) -> int:
    with client() as c:
        return c.post("/appointments", json={"slot_id": slot_id, "patient_name": f"Patient {i}",
                                             "phone": f"0100000{i:04d}"}).status_code


def main() -> None:
    with client() as c:
        slot = first_free_slot(c)
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda i: one(slot, i), range(20)))
    print("status codes:", dict(collections.Counter(codes)))


if __name__ == "__main__":
    main()
