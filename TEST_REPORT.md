# Test Report — 0.9.0 pre-release

Environment: Linux VM, Python 3.12.3, PySide6-Essentials 6.12.1
(Qt offscreen; a local EGL stub was needed on this VM only),
argon2-cffi 25.1.0, openpyxl 3.1.5, pytest.

Result: **21 passed** (`pytest tests -q`).

Coverage: parser golden fixtures (incoming/outgoing/internal,
unconnected, unknown direction, Arabic names, extra fields, bad
encoding/time, normalization), framing partial/multi-record, ingest +
query + summary + extension/phone filters, suspected-repeat kept and
flagged, quarantine incl. truncated frame, spool crash replay with
UUID idempotency, auth lockout/sessions/password policy, IPC
roundtrip, Connect mode against mock PBX, backup/restore + bad-file
rejection, config rollback on port conflict, independence audit
(no Hub/Tarmiz imports), XLSX/PDF export with leading-zero phones and
formula-injection neutralization, UI login/logs/settings/language/
dark/logout-clears-data smoke.

Not verified: Windows service registration/reboot/logout survival,
installer install/upgrade/uninstall, named-pipe ACL, live Avaya
IP Office (any version), code signing/SmartScreen, 1M-record run,
24h soak. Synthetic fixtures do not prove Avaya compatibility.
