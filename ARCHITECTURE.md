# Architecture

Avaya IP Office -> SMDR TCP (Receive default / Connect optional)
-> Collector (framing, source allowlist, backpressure)
-> Durable spool (append-only, fsync, checkpoint)
-> Parser (documented field map, quarantine, quality flags)
-> SQLite WAL (raw + legs + numbers, single writer, migrations)
-> Service core (auth, config apply/rollback, queries, diagnostics)
-> Local IPC (named pipe on Windows; loopback fallback for dev/tests)
-> PySide6 UI (Call Logs, Settings, Login, Setup) -> XLSX/PDF/Print

Decisions: see docs/adr/. Key invariants: row = SMDR leg; Call ID not
unique; spool UUID idempotency; suspected repeats kept+flagged; GUI
never opens the database; no network management interface; no
telemetry/activation/cloud.
