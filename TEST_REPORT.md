# Test Report — 0.9.1-rc.4 (Release Candidate)

Environment: Linux VM (4 cores), Python 3.12.3, PySide6-Essentials
6.12.1 (Qt offscreen; a local EGL stub was needed on this VM only),
argon2-cffi 25.1.0, openpyxl 3.1.5, pytest 9.2.0.

Result: **24 passed** (`pytest tests -q`, 26 s).

Coverage: parser golden fixtures (incoming/outgoing/internal,
unconnected, unknown direction, Arabic names, extra fields, bad
encoding/time, normalization), framing partial/multi-record, ingest +
query + summary + extension/phone filters, suspected-repeat kept and
flagged, quarantine incl. truncated frame, spool crash replay with
UUID idempotency, group-commit counters/checkpoint, auth
lockout/sessions/password policy, IPC roundtrip, Connect mode against
mock PBX, backup/restore + bad-file rejection, backup/restore through
IPC ops with staging basename validation, config rollback on port
conflict, independence audit (no Hub/Tarmiz imports), version
consistency across app/installer/workflow, XLSX/PDF export with
leading-zero phones and formula-injection neutralization, UI
login/logs/settings/language/dark/logout-clears-data smoke.

Windows validation matrix (honest status):

| Item | Status |
|---|---|
| CI build (tests, PyInstaller, Inno Setup, SHA-256, artifacts) | Workflow finalized in docs/; **Not Verified** until owner commits it and it runs green |
| Silent install / service registered+running / UI launch / silent uninstall keeps data | Scripted as CI smoke steps; **Not Verified** until CI runs |
| Install without Python, setup wizard, first record | **Not Verified** (clean Windows) |
| Service survives UI close / logout / reboot, recovery | **Not Verified** (Windows) |
| Named-pipe ACL, ProgramData ACLs, firewall rule | Coded/scripted; **Not Verified** (Windows) |
| SMDR simulator against installed service | Simulator tested vs core on Linux; installed-service path **Not Verified** |
| Login / password change / IP+port change / rollback | Tested vs core on Linux; installed UI **Not Verified** |
| Excel/PDF export, backup/restore, upgrade keeps data | Tested on Linux; Windows upgrade **Not Verified** |
| Live Avaya IP Office UAT | **Not Verified** — steps in AVAYA_LIVE_UAT.md |
| Code signing / SmartScreen | **Not Verified** — RC is unsigned unless signed on release runner |
| 24h soak | **Not Verified** |

Synthetic fixtures do not prove Avaya compatibility. A green build
alone will not prove the operational items above.

## Addendum — frozen-exe startup crash fix (post-rc.1, unreleased)

Owner installed 0.9.1-rc.4 on Windows; `RaneenSMDR.exe` crashed at
startup: `ImportError: attempted relative import with no known parent
package` (`raneen_smdr/__main__.py` line 20). Root cause:
`packaging/ui.spec` used the package module as the PyInstaller entry
script, which runs as top-level `__main__` with no parent package.
Fix: new top-level launcher `scripts/ui_entry.py` (absolute imports),
all three specs audited/annotated, `__main__.py` absolute imports as
defense in depth, CI smoke hardened (frozen exe must run a command
and exit 0; installed UI must show a main window, since an error
dialog keeps the process alive).

New `tests/test_frozen_entry.py` (7 tests) simulates the frozen
invocation for every spec. Full suite after the fix: **31 passed**
(Linux, Qt offscreen). Windows rebuild/reinstall: **Not Verified**
until CI runs and the owner retests the new installer.
