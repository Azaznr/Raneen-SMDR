# Changelog

## Unreleased — customer connection just works (firewall/diagnosis)
- Field case: service Running + listening + zero calls because
  Windows classified the LAN as Public and the installer firewall
  rule covered private/domain only. Installer now creates both
  rules for ALL profiles, narrowly scoped (collector program;
  SMDR ports 7082/9000 from local subnet), with admin consent at
  install; the program rule covers later port changes, and the
  app still drops non-PBX sources.
- Connection settings show a plain-language guided diagnosis when
  listening with zero frames (destination IP/port in Manager,
  Save+Merge, call ends first), detect Public network profile,
  and offer one-click "إصلاح الاتصال" elevated firewall repair.
- First-run wizard and connection settings show the exact
  copyable values to enter in Avaya Manager (this PC IP + port).

## Unreleased — Call Logs auto-update + PBX clock-drift banner
- Call Logs now updates by itself: auto-refresh defaults ON every
  5 seconds (existing installs migrate once; an explicit later
  choice is preserved). Polling checks collector status only and
  reloads the current page/filters once when new records arrive,
  preserving scroll/selection, without a loading flicker; KPIs,
  last-received and the service/PBX badges update live. Paused
  under modal dialogs and during export/print; never counts as
  user activity for the idle lock.
- Clock-drift warning banner when the newest record's date is far
  from when it was received (PBX clock on 2006): explains the
  date filter may hide records and how to fix the PBX clock/NTP.

## Unreleased — PDF/print report layout fix
- PDF export and printing shared a scaling bug: the document was
  laid out at QPdfWriter's default 1200 dpi, shrinking the whole
  report into a corner of an otherwise blank A4 page. Both paths now
  lay out once at 96 dpi across the A4-landscape printable width and
  scale to the device, with a readable header (logo, company, period,
  total), repeated column headers, and page numbers.

## 0.9.1-rc.6 — installer service-stop wait + settings improvements
- Installer: upgrade and uninstall now wait until the collector
  service is really STOPPED (poll 500 ms, up to 30 s) before
  copying files or removing the service; a service that does not
  stop aborts the upgrade with a clear message and untouched
  ProgramData. CloseApplications=yes is now explicit.
- Connection test on Windows: a taken port now reports PORT_IN_USE.
  Python translates WSAEACCES (10013) to errno 13, so classification
  now uses OSError.winerror; collector/probe bind with
  SO_EXCLUSIVEADDRUSE on Windows instead of SO_REUSEADDR (which
  could let another process hijack the SMDR port).
- Account: current username shown read-only; username change and
  password change are separate operations (both gated by the
  current password); show/hide toggles, live strength meter with
  rule checklist, match indicator, inline success/failure banners.
  Password cannot equal the username or the current password.
- Connection: Receive vs Connect explained, only the fields for
  the chosen mode shown, local IP discovery dropdown for the bind
  address, IP/port validation, service / PBX connection / last
  received as three separate status rows, Avaya IP Office setup
  summary, PBX time zone labelled with its relation to record
  times. Test reports the specific reason (port in use, bind IP
  not local, permission, refused, timeout, unreachable) and never
  stops or reconfigures the running collector.
- General: company name and company logo (PNG/JPG ≤512KB, used in
  Excel/PDF/print reports), language, appearance, display time
  zone, date/time format (applied to Call Logs and reports),
  default page size, auto-refresh toggle + interval.
- Data: DB size in B/KB/MB/GB, total/oldest/newest records, DB
  path; retention permanent/30/90/180/365 with its own save,
  explicit confirmation and an automatic backup before any
  deletion (a general settings save can no longer change it);
  manual + scheduled (daily/weekly, newest 7 kept) backups with
  last-backup date/location; restore verifies integrity,
  checksum and schema and shows record count/span before
  confirmation, and keeps a named pre-restore backup.
- Shared: functional groups, narrower unified fields/buttons,
  dropdowns for fixed choices, descriptions for technical
  settings, inline messages, unsaved-changes warning on leaving
  a settings tab or the page.
- Dialogs: stylesheet now applies at QApplication level with
  explicit dialog surface/ink in both modes (black QMessageBox
  with navy text fixed); error messages state the corrective
  action. Not pushed.

## Unreleased — Call Logs main page (owner models)
- Filters: label above every field in two wrapping rows of four,
  Western-digit dates (yyyy-MM-dd) and numeric fields; nothing
  truncates at 1366px. KPI cards: chip + label, number below.
- Service status and PBX connection are separate badges:
  service Running/Stopped vs PBX Connected/Listening/
  Not Configured/Connection Failed (AR/EN), in the sidebar and
  the connection settings line.
- Empty states render inside the table area and distinguish
  loading, service unreachable (retry in place, session kept),
  connection not configured (opens settings), no records in the
  database, and no search match (reset filters).
- Pagination fixed: zero records shows "0 سجل" with Previous/Next
  disabled; a stale page beyond the end re-queries the last page.
- Double-click record details per owner model: status badge,
  call ID/direction/caller/extension/start/ring/connected/hold
  durations (HH:MM:SS)/record state, expandable additional data
  with the original raw SMDR record, and copy-details.
  calls.detail now carries raw_record text. Not pushed.

## Unreleased — About accordion, single-source version, license texts
- About sections are now an accordion (overview/how expanded);
  connection diagrams for Receive/Connect in the setup section;
  user guide opens offline inside the app; full license texts
  (own LICENSE.txt + generated third-party texts) readable and
  copyable inside the app. Avaya trademark disclaimer (Arabic +
  English) in About, LICENSE.txt, README, and notices.
- Version single source: VERSION in src/raneen_smdr/__init__.py;
  pyproject reads it dynamically, scripts/prepare_build.py
  regenerates packaging/version_info.txt and licenses and prints
  the version for CI to pass to Inno Setup (/DAppVersion).
- scripts/generate_licenses.py auto-generates
  THIRD_PARTY_NOTICES.txt and the bundled
  assets/third_party_licenses.json at each build (workflow step
  in docs/build-windows-workflow.yml); installer ships both.
  Not pushed.

## Unreleased — proprietary freeware license
- Owner decision: Raneen SMDR is freeware, NOT open source; all
  rights retained. New bilingual (Arabic + English) LICENSE.txt:
  free use including commercial internal use, redistribution of
  the unmodified official installer only with attribution and no
  fee, no selling/renting, no modification or reverse engineering
  except as permitted by law, ownership retained, as-is/no
  warranty, third-party licenses separate. Referenced in the
  About licenses section, shown as the Inno Setup license page
  and shipped in {app}/licenses, and documented in README.
  Not pushed.

## Unreleased — About tab rebuild
- Settings → About rebuilt per owner model: header card (logo,
  "Call Detail Recording & Reporting", version, free badge) and
  scrollable section cards — program overview, how it works with
  a flow diagram (Avaya SMDR TCP → collector service → durable
  spool/parser → SQLite → UI/reports), setup & connection guide
  summary with a button opening the full bundled guide, how to
  use, security & data privacy, and licenses & copyright listing
  every third-party component/version/license from
  THIRD_PARTY_NOTICES (PySide6/Qt LGPL-3.0 dynamic linking,
  Astryx MIT inspiration only, Avaya trademark note). Arabic RTL
  / English LTR, Astryx navy/teal. Not pushed.

## Unreleased — Contact Us support center
- Settings → Contact Us is now a support center (owner model):
  official channels (email aziz@oprasolutions.com, WhatsApp
  +966507746779 via wa.me, GitHub Azaznr/Raneen-SMDR, website
  new.oprasolutions.com) with Open + Copy buttons, support cards
  (report a problem / suggest a feature via prefilled mailto with
  version only, bundled user guide avaya-setup-ar/en.md now shipped
  in the PyInstaller bundle and installer {app}/docs, redacted
  diagnostics export), and a local/no-telemetry privacy note.
  Astryx navy/teal, Arabic RTL / English LTR. Links open only on
  click; nothing is sent automatically. Not pushed.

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

## 0.9.1-rc.5 — frozen UI exe missing PySide6 fix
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
