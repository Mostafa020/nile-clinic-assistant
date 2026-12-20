"""Safety net. Runs the booking and upload rules against the RUNNING app.

    python -m labs.check_all
"""
import sys
import uuid

from labs._client import client

results: list[tuple[str, bool]] = []


def check(name: str, ok: bool) -> None:
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name)


def main() -> None:
    c = client()
    check("health is ok", c.get("/health").json() == {"status": "ok"})
    docs = c.get("/doctors")
    check("GET /doctors -> 200 and a list", docs.status_code == 200 and len(docs.json()) >= 1)
    check("unknown doctor slots -> 404", c.get("/doctors/9999/slots").status_code == 404)
    slots = c.get("/doctors/4/slots").json()
    check("slots listed for a doctor", len(slots) >= 3)
    s1, s2, s3 = slots[0]["id"], slots[1]["id"], slots[2]["id"]
    phone = "01055556666"
    body = {"slot_id": s1, "patient_name": "Check Patient", "phone": phone}
    r = c.post("/appointments", json=body)
    check("book -> 201 with a reference", r.status_code == 201 and r.json()["reference"].startswith("NFC-"))
    ref = r.json()["reference"]
    check("same slot again -> 409", c.post("/appointments", json=body).status_code == 409)
    check("bad phone -> 422 and value not echoed",
          (lambda x: x.status_code == 422 and "abc" not in x.text)(c.post("/appointments", json={**body, "phone": "abc"})))
    check("slot that does not exist -> 404", c.post("/appointments", json={**body, "slot_id": 999999}).status_code == 404)
    key = uuid.uuid4().hex
    a = c.post("/appointments", json={**body, "slot_id": s2}, headers={"Idempotency-Key": key})
    b = c.post("/appointments", json={**body, "slot_id": s2}, headers={"Idempotency-Key": key})
    check("same Idempotency-Key -> same booking", a.json()["reference"] == b.json()["reference"])
    check("lookup with the right phone -> 200", c.get(f"/appointments/{ref}", headers={"X-Phone": phone}).status_code == 200)
    check("lookup with another phone -> 404", c.get(f"/appointments/{ref}", headers={"X-Phone": "01099998888"}).status_code == 404)
    mv = c.put(f"/appointments/{ref}", json={"new_slot_id": s3}, headers={"X-Phone": phone})
    check("reschedule to a free slot -> 200", mv.status_code == 200)
    mv2 = c.put(f"/appointments/{ref}", json={"new_slot_id": s2}, headers={"X-Phone": phone})
    check("reschedule into a taken slot -> 409", mv2.status_code == 409)
    still = c.get(f"/appointments/{ref}", headers={"X-Phone": phone}).json()
    check("...and the booking did not move", still["start_time"] == slots[2]["start_time"] and still["status"] == "booked")
    check("cancel -> 204", c.delete(f"/appointments/{ref}", headers={"X-Phone": phone}).status_code == 204)
    check("cancel again -> 204 (idempotent)", c.delete(f"/appointments/{ref}", headers={"X-Phone": phone}).status_code == 204)
    check("slot is free again after cancel", s3 in [s["id"] for s in c.get("/doctors/4/slots").json()])
    bad = c.post("/documents", files={"file": ("evil.exe", b"MZ")})
    check("upload .exe -> 415", bad.status_code == 415)
    check("upload fake pdf -> 422", c.post("/documents", files={"file": ("x.pdf", b"not a pdf")}).status_code == 422)
    passed = sum(ok for _, ok in results)
    print(f"\n{passed}/{len(results)} checks passed")
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
