import os
import httpx

API = os.getenv("API_URL", "http://localhost:8000")


def client() -> httpx.Client:
    return httpx.Client(base_url=API, timeout=120)


def first_free_slot(c: httpx.Client, doctor_id: int = 1) -> int:
    slots = c.get(f"/doctors/{doctor_id}/slots").json()
    if not slots:
        raise SystemExit("No free slots. Run: python -m scripts.setup_db")
    return slots[0]["id"]
