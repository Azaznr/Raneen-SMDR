# Changelog

## 0.9.1-rc.1 — Release Candidate (pre-release, not public-ready)
- GUI connects to the collector service over the named pipe with a
  restricted DACL; no direct ProgramData/SQLite access, no second
  collector. Service-unavailable state is shown honestly.
- Backup/restore through the service (backups/ + staging/, basename
  only); restore drains the spool so old records cannot resurrect.
- Installer fixes: valid AppId GUID, RaneenSMDRUsers group,
  LocalService/GUI-group ACLs, private/domain firewall program rule,
  upgrade stops and reuses the service, silent uninstall keeps data.
- Ingestion group-commit + WAL NORMAL/checkpoint-after-sync:
  production ingest 38 -> 205 records/s on the slow VM disk.
- Windows CI workflow finalized: fail-stop tests, PyInstaller,
  Inno Setup installer `RaneenSMDR-Setup-v0.9.1-rc.1-x64.exe`,
  silent install/service/UI/uninstall smoke, SHA-256, artifacts.
  Build success Not Verified until the workflow runs on GitHub.
- 24 automated tests; 1M-record benchmark measured (see
  PERFORMANCE_REPORT.md). Live Avaya UAT steps in AVAYA_LIVE_UAT.md.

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
