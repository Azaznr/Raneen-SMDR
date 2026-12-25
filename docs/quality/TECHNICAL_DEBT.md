# Technical Debt Register — Raneen SMDR

Classified from the 2026-12-25 desloppify baseline (131 mechanical +
82 review findings). Severity = business/security impact; risk =
implementation risk of the fix.

## High severity

| Finding | Impact | Risk | Effort |
|---|---|---|---|
| GUI backup/restore bypass backend abstraction + session gate via `hasattr(backend,'core')` (dev/local path; installed pipe path is gated) | Auth consistency | Medium | M |
| AuthService/backup reach into `db.conn`/`db._lock`/ServiceCore privates | Boundary integrity | Medium | M |
| Named-pipe DACL silent fallback to default DACL | Security posture invisible | Low | S — **fixed (logging)** |
| Collector default `on_frame` arity bug (2 vs 3 args) | Latent crash | Low | S — **fixed** |
| Oversized newline-terminated frame bypassed MAX_FRAME | Quarantine bypass | Low | S — **fixed** |
| B608 SQL string construction ×7 in db.py | Must verify allowlists; values are parameterized, identifiers from fixed maps (verify per site before suppressing) | Medium | M |
| B104 bind 0.0.0.0 ×9 | Intentional for SMDR receive mode + source-IP filter; document per site, do not blanket-suppress | Low | S |

## Medium severity

- MainWindow 819 LOC god class; Database 522 LOC many responsibilities;
  ServiceCore dispatcher+composition. Splitting is T4/high-risk during
  RC field trial — schedule after v1.0 UAT, behind tests.
- Dict-bag contracts (config/IPC/rows) + stringly-typed categories:
  introduce TypedDict/Literal at IPC/config boundary incrementally.
- IPC transport duplication (recv_exact, token capture) across loopback
  and named pipe; collector receive/connect loop duplication.
- Test strategy: sleep-based sync, circular parser oracle (simulator
  layout as truth), Windows path pragma-no-cover, failure-path gaps
  (spool corruption, restore rollback, auth expiry).
- Dependency health: pywin32/tzdata unpinned; manual hashless
  requirements.lock duplicated by pyproject/workflow; argon2 optional
  dual path cannot verify hashes when absent (status signal missing).
- Error consistency: five error-return shapes; raw SCREAMING codes in
  UI; no logging in src/ (partially fixed: ipc.py now logs).
- Config seam accepts unvalidated/dead keys (retention, display tz).

## Low severity

- Orphaned entry-point files (false positives: main_window, simulator,
  windows_service, benchmark are entry points, not dead code).
- Naming: validate_*/test_*/noun-actions; magic numbers; loose type
  annotations; function-level imports (mostly fixed for utc_now).
- Simulator ships in production package; flat 14-file core;
  `__future__ annotations` residue; docs split root vs docs/.

## Explicitly not debt / not to "fix" for score

- B104 in receive mode is the product requirement (Avaya pushes to us),
  mitigated by source-IP filtering + firewall rule.
- One row = one SMDR leg, Call ID non-unique, connected ≠ human
  answered: domain rules, never refactor away.
