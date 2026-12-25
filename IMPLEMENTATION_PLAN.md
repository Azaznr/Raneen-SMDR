# Implementation Plan

Phases per engineering reference section 14. Status at 0.9.0 pre-release:

| Phase | Scope | Status |
|---|---|---|
| P0 Discovery | Reference review, Hub parser review, stack spike (PySide6/Argon2 verified in venv), ADR | Done |
| P1 Core engine | TCP receive+connect, framing, durable spool, parser, SQLite migrations, quarantine, dedup, recovery | Done, tested |
| P2 Desktop/IPC | Auth, Login, Setup wizard, Call Logs, Settings, AR/EN, light/dark, backup/restore | Done, UI smoke-tested offscreen |
| P3 Reports/query | Filters/sort/pagination, XLSX/PDF/print, benchmark 1k/10k/100k | Done (1M not run) |
| P4 Packaging/QA | PyInstaller specs, Inno Setup script, CI workflow file, service code | Scripts done; Windows build/install/signing NOT verified |
| P5 Public release | Signed installer, download page, UAT on live Avaya | Not started — blocked on P4 evidence + owner decisions (publisher, support contact) |
