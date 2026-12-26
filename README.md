# Raneen SMDR

Free, local-first Windows desktop application that collects Avaya IP
Office SMDR call records over TCP and provides search, filtering, and
Excel/PDF/print reports. Arabic RTL and English LTR, light/dark.

- **Independent product.** No runtime dependency on Raneen Hub or
  TarmizCore: no activation, no license key, no registration, no
  telemetry, no internet requirement for core functionality.
- **Two screens only:** Call Logs and Settings (plus Login and
  first-time Setup).
- **Unit of count:** one row per accepted SMDR record/leg — never
  presented as unique calls.
- **Data stays local:** SQLite (WAL) under ProgramData; raw records
  retained; durable spool with crash replay.

## Status (version honesty)

Target product version is **1.0.0**. This tree is **0.9.1-rc.5
(Release Candidate, pre-release)**: core, UI, tests, and packaging are
implemented and tested on Linux (Qt offscreen), and the Windows CI
workflow in `docs/build-windows-workflow.yml` is finalized for the
owner to commit as `.github/workflows/build-windows.yml`. The Windows
installer build, code signing, clean-Windows install, and live Avaya
UAT gates have **not** yet been passed (Not Verified). Do not publish
as a public release until `RELEASE_CHECKLIST.md` is fully evidenced.
Field-trial steps: `AVAYA_LIVE_UAT.md`; notes: `RELEASE_NOTES.md`.

## Development

```bash
python -m venv .venv && .venv/bin/pip install -e . pytest
QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests -q
.venv/bin/python -m raneen_smdr collector --data-dir ./data-dev
.venv/bin/python -m raneen_smdr ui --data-dir ./data-dev
.venv/bin/python -m raneen_smdr simulator --port 9000 --count 10
```

Windows build: see `docs/build-windows-workflow.yml` (owner commits it
as `.github/workflows/build-windows.yml`) and `packaging/`.
Avaya setup: `docs/avaya-setup-ar.md` / `docs/avaya-setup-en.md`.

## License

Raneen SMDR is **proprietary freeware — not open-source software**.
Use is free, including commercial internal use, with no activation
or registration. The official installer may be redistributed
unmodified and free of charge with attribution; selling, modifying,
or reverse engineering the software is prohibited except as
permitted by law. All rights are retained by the product owner.
Full terms (Arabic + English): [`LICENSE.txt`](LICENSE.txt), also
shown by the installer and shipped in `{app}\licenses`.
Third-party open-source components remain under their own licenses:
see [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

Avaya and Avaya IP Office are trademarks belonging to their owners.
Raneen SMDR is an independent product; it is not an official Avaya
product and is not endorsed by Avaya unless documented otherwise.
