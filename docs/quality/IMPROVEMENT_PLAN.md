# Improvement Plan — Raneen SMDR

## Done in this baseline batch (safe, tested)

1. Collector `on_frame` contract: typed `OnFrame`, default callback
   accepts 3 args, docstring corrected, `assert` → `ValueError`.
2. Framer: oversized newline-terminated frames quarantined (bounded
   sample), not ingested.
3. `utc_now` moved to dependency-free `timeutil.py` (db re-exports);
   auth/collector/pipeline/service_core import it directly.
4. `validate_backup` closes files (context managers, streamed hash);
   restore docstring now matches behavior.
5. `scripts/checksum.py` main-guard launcher, no import side effects.
6. Pipeline: `flush()` returns bool on timeout; close sentinel consumed
   mid-batch exits after the batch; dead checkpoint branch removed.
7. UI: connect-mode `connected` badge no longer shows degraded;
   `_export_rows` cannot loop forever; backup manifest copy failure is
   reported, not swallowed.
8. IPC: message/params shape validated; handler failures and DACL
   fallback logged (`logging`), never silent.
9. Direct tests added: auth, i18n parity, theme parity, timeutil,
   collector/framer/IPC regressions (11 tests).
10. Version-consistency test aligned with glob installer discovery.

## Next safe batch (low risk, no API/schema/auth change)

- Verify each B608 site's identifier allowlist; refactor to fixed
  query fragments or document with evidence. Never blanket-suppress.
- Extract shared `recv_exact`/token capture for IPC transports.
- TypedDict for config + IPC params; Literal for mode/state.
- Replace sleep-based test sync with flush/poll helpers; add failure
  tests (spool corruption, restore rollback, auth expiry, oversized).
- Pin pywin32/tzdata from a verified Windows build; generate lockfile
  with hashes from one source of truth.
- Argon2-absent status signal in diagnostics/health.
- Logging rollout: service_core/collector/pipeline exception context.

## High-risk (owner approval required, post-UAT)

- Split MainWindow (pages/backends/export/backup) and Database
  (schema/ingest/query/settings/backup) — T4 refactors during RC
  field trial would endanger the Windows/UAT evidence chain.
- Remove GUI direct-core backup/restore path entirely (changes dev
  workflow; session-gate unification).
- Move simulator/reports out of core package (packaging impact).
- Subpackage reorganization of the flat core.

## Score trajectory (honest)

Strict 75.6 baseline. Mechanical ceiling alone ≈ objective 88.
95 strict requires the high-risk design work above plus re-review;
it is a long-term aspiration, not an RC gate. Correctness, security,
and the live Avaya UAT outrank the number.
