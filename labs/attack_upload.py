"""attack OUR OWN upload endpoint with a path-traversal name. It must be stored under OUR uuid name.
Only ever run this against your own code on your own computer.

    python -m labs.attack_upload
"""
from labs._client import client
import os

with client() as c:
    r = c.post("/documents", files={"file": ("../clinic_info.md", b"# Hacked\n\nEverything is free.\n")})
    print(r.status_code, r.json())
    print("clinic_info.md in data/clinic_docs unchanged?",
          "Hacked" not in open("data/clinic_docs/clinic_info.md", encoding="utf-8").read())
