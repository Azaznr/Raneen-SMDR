# Changelog

## 0.9.0 — pre-release (not public-ready)
- Independent SMDR collector (Receive/Connect), durable spool, parser
  with quarantine and quality flags, SQLite WAL schema + migrations.
- Desktop UI: Call Logs + Settings + Login + Setup, Arabic RTL /
  English LTR, light/dark, Astryx design language.
- Search/filter/sort/pagination, KPI summary in record units,
  Excel/PDF/print export, backup/restore with rollback.
- Argon2id auth with lockout, idle lock, OS-admin account reset tool.
- Windows service host code, Inno Setup script, PyInstaller specs,
  GitHub Actions Windows build workflow (owner commits workflow file).
- 21 automated tests; benchmark measured at 1k/10k/100k records.
- Pending: Windows build/install/signing, live Avaya UAT, 1M benchmark.
