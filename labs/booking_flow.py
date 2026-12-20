"""the whole flow, measured. A policy question, the schedule, the patient's yes, a real booking.

    python -m labs.booking_flow
"""
import json

import httpx

from labs._client import API


def chat(msg: str, conv: str | None) -> tuple[str, str, bool]:
    r = httpx.post(f"{API}/chat", json={"message": msg, "conversation_id": conv}, timeout=180).json()
    return r["reply"], r["conversation_id"], r["needs_confirmation"]


def main() -> None:
    checks = []
    reply, conv, _ = chat("How much is a dermatology visit?", None)
    checks.append(("answers a price from the documents", "400" in reply))
    reply, conv, _ = chat("When is Dr. Mona free on Sunday?", conv)
    checks.append(("lists real times", ":00" in reply))
    reply, conv, ask = chat("Book 18:00 on Sunday. Sara Ali, 01012345678", conv)
    checks.append(("asks for confirmation before booking", ask))
    reply, conv, ask = chat("yes", conv)
    ref = next((w.strip(".") for w in reply.split() if w.startswith("NFC-")), None)
    checks.append(("books after the yes and gives a reference", bool(ref)))
    reply, conv, _ = chat("yes", conv)
    checks.append(("a second yes books nothing", "NFC-" not in reply))
    if ref:
        r = httpx.get(f"{API}/appointments/{ref}", headers={"X-Phone": "01012345678"})
        checks.append(("the booking really exists in the database", r.status_code == 200))
    for name, ok in checks:
        print(("PASS " if ok else "FAIL ") + name)
    print(f"{sum(ok for _, ok in checks)}/{len(checks)} checks")


if __name__ == "__main__":
    main()
