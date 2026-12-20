# AD-2: PostgreSQL + pgvector in Docker (SQLite only to learn)
**Status:** accepted

**Context.** The app forgot everything on restart. SQLite was perfect for learning (one file, nothing to install), but it does not check foreign keys by default, handles few concurrent writers, and has no vector search.

**Options.** SQLite · PostgreSQL installed on each laptop · PostgreSQL in Docker.

**Decision.** PostgreSQL with the pgvector extension, run with `docker compose up -d db`, schema written once as SQLAlchemy classes. `DATABASE_URL` picks the database.

**Consequences.** + constraints always enforced (`one_booking_per_slot`, foreign keys, status checks), vector search and full-text search in the same database, one backup and one transaction. − Docker is required on every machine.
