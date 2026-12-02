# ADR 0005: SQLite, with light PostgreSQL portability

Status: accepted

## Context
Two users, one household, a few thousand rows per year. SQLite is sufficient and operationally simple. A future PostgreSQL move is possible but not planned.

## Decision
- SQLite in WAL mode with foreign keys enforced.
- SQLAlchemy 2 and Alembic for access and migrations.
- Keep schema types portable: integers for money, ISO dates, text, explicit constraints. Avoid SQLite-only features.
- No abstraction layer built for a hypothetical migration.
- One database file backed up with a consistent method (SQLite online backup, not a file copy while writing), encrypted, with a tested restore.

## Consequences
- Simple local and VPS operation.
- Concurrency is limited to a single writer. Acceptable for this workload.
- Encryption at rest protects stolen backups and disks. It does not protect against a compromised running host (see `security/THREAT_MODEL.md`).
