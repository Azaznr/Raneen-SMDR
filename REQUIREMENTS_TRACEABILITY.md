# Requirements Traceability (FR -> implementation -> evidence)

| FR | Implementation | Evidence |
|---|---|---|
| FR-01 single EXE install | packaging/installer.iss, specs, docs/build-windows-workflow.yml | Finalized for RC; Windows build NOT verified until CI runs |
| FR-02 setup wizard | ui setup page, setup.initialize | UI smoke test |
| FR-03 background collection | collector + windows_service + group-commit pipeline | Receive/Connect/group-commit tests; service on Windows NOT verified |
| FR-04 framing/raw/quarantine | collector.Framer, spool, parser | Framer + quarantine tests |
| FR-05/06/07 logs/filters/summary | db.query_calls/summary, UI | Ingest/query/summary tests |
| FR-08 XLSX/PDF/print | reports.py, UI export | Export tests incl. formula injection |
| FR-09 login/lock/reset | auth.py, admin-reset | Lockout/session tests |
| FR-10 connection settings | service_core config apply/rollback | Port-conflict rollback test |
| FR-11 company/lang/tz/theme | settings general tab | UI smoke (AR/EN, dark) |
| FR-12 backup/restore | db.backup_to, backup.restore_database, data.backup/data.restore IPC | Backup/restore + IPC staging tests |
| FR-13 about/contact | settings tabs (no invented contacts) | Code; owner must supply official contact |
| FR-14 diagnostics/storage | diagnostics.get (redacted), data.stats | Code + stats in tests |
| FR-15 upgrade preserves data | ProgramData separation, migrations, installer PrepareToInstall | Code/script; Windows upgrade NOT verified |
| FR-16 manual update check | Settings > Updates placeholder text | Not implemented (S priority) |
| FR-17 light/dark/system | ui/theme.py | UI smoke dark |
| FR-18 detail view | call detail dialog, calls.detail | Code; column chooser not implemented |
| FR-19 retention/disk | db.apply_retention, disk_status | Code; not auto-applied by default |
