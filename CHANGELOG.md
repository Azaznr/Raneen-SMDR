# Changelog

## Unreleased — owner logo & navy/teal identity
- Owner logo (R + connection waves + bar columns) integrated:
  Midnight Navy #142A40 / Teal #00A89C identity across Astryx
  tokens (teal AA-darkened/lifted per mode), full logo in the
  navy sidebar, login, setup wizard and About (light/dark
  variants), symbol as Windows app/window/taskbar icon, logo in
  Excel/PDF/print report headers, installer SetupIconFile and
  shortcut icons. Artwork ships as text SVG assets; PNG/ICO are
  generated from it by scripts/make_icon.py (pure Python, CI
  regenerates before packaging) so no binary needs committing.
  Not pushed (owner instruction).

## Unreleased — first-run setup gate, auth lock, service reachability
- Owner screenshots: fresh install showed login instead of the
  setup wizard, Settings/Call Logs were reachable without login,
  and the collector service was unreachable. Root causes: nav was
  always enabled and show_page had no auth guard; service-down
  routed to a dead login; the named-pipe DACL allowed only the
  RaneenSMDRUsers group, whose membership does not enter the
  installing user's logon token until next logon; the installer
  never verified the service actually started.
- Fixes: health reports setup_required/account_exists; setup is
  validated before account creation with rollback on apply
  failure; UI locks nav/pages until login and clears data on
  logout; service-down shows Arabic guidance + Retry with auto
  re-check and a short status badge; pipe DACL also allows
  Authenticated Users/LocalService (local-only pipe, app auth
  still gates data); installer verifies service RUNNING.
- Timezone defaults from the OS and is a dropdown everywhere
  (no free text); port/numeric fields use Western digits.
  All UI errors are friendly localized text, never raw codes.
  Not pushed (owner instruction).

## Unreleased — Astryx design language, all screens
- Full Astryx token system in Qt styles (semantic roles, ink
  variants for AA contrast, info/focus/disabled/hover roles),
  4px spacing, radius 12/8/999, styles for dialogs, menus,
  combo popups, scrollbars, progress, tooltips and disabled/
  focus states; RTL-aware nav alignment. Login field labels,
  KPI chips, filter card, empty-state card, detail-dialog form.
  No functional change. Not pushed (owner instruction).

## 0.9.1-rc.4 — frozen UI exe missing PySide6 fix
- Fixed installed `RaneenSMDR.exe` crashing at startup with
  `ModuleNotFoundError: No module named 'PySide6'` (owner
  screenshot after installing 0.9.1-rc.2). All PySide6 imports
  are function-local and nothing failed when the Windows bundle
  lacked Qt; the simulator CI smoke never imports Qt, so it
  passed. `packaging/ui.spec` now `collect_all("PySide6")`,
  lists the Qt modules as hidden imports, and refuses to build
  when PySide6 is not importable in the build environment.
- New `ui-check` command imports PySide6 + the UI module and
  exits 0 without showing a window; Windows CI runs it against
  the frozen exe (offscreen), verifies PySide6 after dependency
  install, and asserts `dist\RaneenSMDR\_internal\PySide6`
  exists. Windows rebuild/reinstall is Not Verified until CI
  runs and the owner retests.

## Unreleased — frozen-exe startup crash fix
- Fixed installed `RaneenSMDR.exe` crashing at startup with
  `ImportError: attempted relative import with no known parent
  package` (owner screenshot after installing 0.9.1-rc.2).
  Root cause: `packaging/ui.spec` pointed PyInstaller at the package
  module `src/raneen_smdr/__main__.py`, which PyInstaller runs as a
  top-level `__main__` with no parent package. The UI now enters
  through the top-level absolute-import launcher
  `scripts/ui_entry.py`, like the service and admin tools already
  did; `raneen_smdr/__main__.py` also uses absolute imports as
  defense in depth. All three specs audited and annotated.
- Regression tests `tests/test_frozen_entry.py` simulate the frozen
  invocation (launcher executed as a top-level script, no parent
  package) for every spec.
- Windows CI smoke hardened: frozen UI exe must run a real command
  and exit 0, and the installed UI must show a real main window --
  a PyInstaller error dialog keeps the process alive and previously
  passed the "still running" check. Windows rebuild/reinstall of
  this fix is Not Verified until CI runs and the owner retests.

## 0.9.1-rc.2 — Release Candidate (pre-release, not public-ready)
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
  Inno Setup installer `RaneenSMDR-Setup-v0.9.1-rc.2-x64.exe`,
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
