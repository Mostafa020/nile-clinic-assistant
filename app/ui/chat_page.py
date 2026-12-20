"""The chat page. It is just another client of the API: it never imports the app,
so it cannot skip a rule. The limits and the patient's "yes" live in the API.

Run:  streamlit run app/ui/chat_page.py
"""
import json
import os

import httpx
import streamlit as st

API_URL = os.getenv("API_URL", "http://localhost:8000")

st.set_page_config(page_title="Nile Family Clinic", page_icon="🩺")
st.title("🩺 Nile Family Clinic")
st.caption("Ask about the clinic, check doctors' free times, and book. Arabic or English. "
           "I never book without your yes. (Educational prototype, not medical advice.)")

# Streamlit reruns this file on every interaction: keep only what is on screen in session_state.
ss = st.session_state
ss.setdefault("history", [])            # [{"role", "content", "sources"}]
ss.setdefault("conversation_id", None)
ss.setdefault("awaiting_yes", False)


def stream_chat(message: str):
    """Yield (event, data) from the SSE stream. A stream that ends without `done` means: cut off."""
    payload = {"message": message, "conversation_id": ss.conversation_id}
    event = None
    try:
        with httpx.stream("POST", f"{API_URL}/chat/stream", json=payload, timeout=120) as r:
            if r.status_code != 200:     # refused before the start (e.g. too long): a normal error
                yield "error", {"message": r.json().get("message", "The request was refused.")}
                return
            for line in r.iter_lines():
                if line.startswith("event:"):
                    event = line[6:].strip()
                elif line.startswith("data:") and event:
                    yield event, json.loads(line[5:].strip())
                    event = None
    except httpx.HTTPError:
        yield "error", {"message": "I cannot reach the assistant right now. Please try again."}


def send(message: str):
    ss.history.append({"role": "user", "content": message, "sources": None})
    with st.chat_message("user"):
        st.write(message)
    with st.chat_message("assistant"):
        status, box = st.empty(), st.empty()
        text, sources, finished = "", None, False
        for ev, data in stream_chat(message):
            if ev == "status":
                status.caption(f"⏳ {data['text']}")
            elif ev == "token":
                text += data["text"]
                box.write(text + "▌")
            elif ev == "sources":
                sources = data["evidence"]
            elif ev == "confirm":
                ss.awaiting_yes = True
            elif ev == "changed":
                ss.awaiting_yes = False
            elif ev == "error":
                text = data["message"]
                box.error(text)
                finished = True
            elif ev == "done":
                ss.conversation_id = data["conversation_id"]
                finished = True
        status.empty()
        if not finished:
            text += "\n\n⚠️ The answer was cut off. Please try again."
        if text and not text.startswith("⚠"):
            box.write(text)
        if sources:
            with st.expander("Sources"):
                st.text(sources)               # shown as text, never as HTML
    ss.history.append({"role": "assistant", "content": text, "sources": sources})


# ---------------------------------------------------------------- sidebar: documents (FR-7)
with st.sidebar:
    st.header("Clinic documents")
    up = st.file_uploader("Upload pdf / txt / md", type=["pdf", "txt", "md"])
    if up is not None and st.button("Upload"):
        r = httpx.post(f"{API_URL}/documents", files={"file": (up.name, up.getvalue())}, timeout=300)
        if r.status_code in (200, 201):
            d = r.json()
            st.success(f"{d['name']}: {d['chunks']} chunks")
            for w in d.get("warnings", []):
                st.warning(w)
        else:
            st.error(r.json().get("message", "Upload failed."))
    if st.button("New conversation"):
        ss.history, ss.conversation_id, ss.awaiting_yes = [], None, False
        st.rerun()

# ---------------------------------------------------------------- the conversation
if not ss.history:
    st.info("Try: “Which doctors work on Thursday?”, “How much is a dermatology visit?”, or “أريد حجز كشف أطفال”.")
for m in ss.history:
    with st.chat_message(m["role"]):
        st.write(m["content"])
        if m.get("sources"):
            with st.expander("Sources"):
                st.text(m["sources"])

if ss.awaiting_yes:
    c1, c2 = st.columns(2)
    if c1.button("✅ Yes, go ahead", use_container_width=True):
        send("yes")
        st.rerun()
    if c2.button("❌ No", use_container_width=True):
        send("no")
        st.rerun()

if prompt := st.chat_input("Ask or book…"):
    send(prompt)
