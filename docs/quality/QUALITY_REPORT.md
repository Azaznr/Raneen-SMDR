# Quality Report — Raneen SMDR (Desloppify Initiative)

Date: 2026-12-25 · Tool desloppify 1.0 pinned · Branch prepared
locally `quality/desloppify-baseline` (parent pushes; no merge to main
without owner approval).

## Scores before / after

| Score | Baseline | After safe batch + rescan |
|---|---|---|
| Objective (mechanical) | 84.0 | **88.4** |
| Overall | 75.6* | 76.7 |
| Strict | 75.6* | 75.5 |
| Verified strict | 84.0 | 88.4 |

\* After blind subjective import; pre-review strict was 21.0 with
subjective unassessed. Strict did not rise because resolved review
items reopen on rescan until a fresh blind re-review credits them —
reported as-is, not gamed. Dimension moves: Test health 72.8→85.4,
Security 87.1→88.3, File health 83.5→84.2, Code quality 82.3→83.0,
Duplication 99.5→99.6.

## Resolved (19 review findings, in plan + code + tests)

Collector callback arity/docstring, framer MAX_FRAME bypass, flush
silent timeout, IPC unvalidated JSON shape, DACL silent fallback,
utc_now hub import, checksum side effects/convention, stale lazy
imports, validate_backup unclosed files, backup manifest silent
failure, restore docstring, connected badge, export loop, dead
checkpoint branch, pipeline sentinel, noop entry lines.

## Unresolved

188 open work items after rescan (82 review, 47 smells, 24 dict_keys,
18 security, 7 structural, 4 orphaned false-positive entry points,
4 test_coverage, 1 signature, 1 boilerplate). Largest: MainWindow/
Database concentration, dict-bag contracts, type safety 66.5, test
strategy 65.5, B608/B104 verification, dependency pinning. See
TECHNICAL_DEBT.md / IMPROVEMENT_PLAN.md.

## Tests

Baseline 28 passed / 1 failed / 2 libEGL errors → after batch
**40 passed / 0 failed / 2 libEGL errors** (same VM environment
limitation; Windows CI remains authority for Qt UI tests).
11 new direct/regression tests in `tests/test_quality_regressions.py`.

## Performance / security implications

No hot-path changes: framer bound check is O(1) per frame; backup
hash now streamed (lower memory); logging only on failure paths.
Security posture improved (DACL fallback visible, IPC shape
validation, manifest failure surfaced). No auth/schema/API/installer
behavior changed. Ingestion performance not re-measured (no pipeline
hot-path change); prior 1M-record numbers stand.

## Remaining risks / next steps

1. Owner commits `docs/quality/code-quality-workflow.yml` as
   `.github/workflows/code-quality.yml` (Muse cannot push workflows).
2. B608 site-by-site verification before any suppression.
3. Post-UAT: MainWindow/Database splits with owner approval.
4. Fresh blind re-review after next batch to credit subjective gains.
5. Windows build/UAT/signing gates unchanged — Not Verified.
