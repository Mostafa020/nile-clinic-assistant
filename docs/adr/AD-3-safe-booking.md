# AD-3: Safe booking: row lock + idempotency key + one transaction
**Status:** accepted

**Context.** Three things go wrong with writes in real life: two patients at the same moment (race), the same request twice (lost reply), a crash in the middle.

**Decision.**
1. `SELECT ... FOR UPDATE` on the slot's row before checking it; the unique partial index `one_booking_per_slot` stays as the last line of defence.
2. `Idempotency-Key` header: the key column is `UNIQUE`; the same key returns the same booking. Uploads use their `sha256` as the key.
3. One transaction per change (booking, reschedule, upload). Files can't join a transaction, so: new file first, rows next, old file last.

**Alternatives.** Only the unique index (clients get a 500 in a rush); dedupe by patient+slot (a real second booking by the same person would be blocked); try/except that undoes step 1 (it can fail too).

**Consequences.** + `labs/rush.py` gives one 201 and nineteen 409s every run. − a booked-slot row lock is held for the length of the transaction (kept tiny).
