"""watch the SSE events arrive, with the second each one came.
Streaming does not make the answer faster; it makes the FIRST thing the patient sees come at 0 s.

    python -m labs.stream "Is the pediatrician free on Monday?"
"""
import json
import sys
import time

import httpx

from labs._client import API

msg = " ".join(sys.argv[1:]) or "Which doctors work on Thursday?"
t0, event = time.perf_counter(), None
with httpx.stream("POST", f"{API}/chat/stream", json={"message": msg}, timeout=180) as r:
    for line in r.iter_lines():
        if line.startswith("event:"):
            event = line[6:].strip()
        elif line.startswith("data:"):
            data = json.loads(line[5:])
            print(f"{time.perf_counter() - t0:5.1f}s  {event:8} {str(data)[:100]}")
