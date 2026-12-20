"""The API contract that needs no database: validation errors name the field and never echo the value."""
from fastapi.testclient import TestClient

from app.main import create_app


def test_bad_phone_is_422_and_not_echoed():
    client = TestClient(create_app())  # no `with`: the lifespan (database check) is not run
    r = client.post("/appointments", json={"slot_id": 1, "patient_name": "Omar", "phone": "abc"})
    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert "abc" not in r.text
    assert any(d["field"].endswith("phone") for d in body["details"])


def test_health():
    assert TestClient(create_app()).get("/health").json() == {"status": "ok"}
