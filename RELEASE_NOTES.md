# Raneen SMDR v0.9.1-rc.3 — Release Notes (Pre-release)

**Status: Release Candidate for field trial. Not a public stable
release.** Unsigned unless the release runner signs it; SmartScreen
warning is expected on unsigned builds. Do not publish as v1.0.0
before live Avaya UAT (`AVAYA_LIVE_UAT.md`), clean-Windows install
evidence, and Authenticode signing.

## What it is
Free, local-first Windows desktop app collecting Avaya IP Office SMDR
records over TCP (Receive default, Connect optional): search/filter,
Excel/PDF/print reports, Arabic RTL / English LTR, light/dark.
Independent of Raneen Hub and TarmizCore; no activation, no telemetry,
no internet needed. One row = one SMDR record/leg, never unique calls.

## Install
Run `RaneenSMDR-Setup-v0.9.1-rc.3-x64.exe` as administrator. It installs
the UI, the `RaneenSMDRCollector` Windows service (LocalService,
auto-start, recovery restarts), a local `RaneenSMDRUsers` group, a
private/domain firewall rule for the collector program, and data under
`C:\ProgramData\Raneen\SMDR` (preserved on upgrade and uninstall).
First launch runs the setup wizard (account + Avaya IP/port).
Verify the download against the `.sha256` file.

## Changes since 0.9.0 pre-release
- GUI now talks to the collector service over the named pipe (ACL:
  SYSTEM/Administrators/RaneenSMDRUsers); it no longer opens the
  ProgramData database or starts a second collector.
- Backup/restore work through the service (backups/ + staging/).
- Installer: valid AppId, service-account and GUI-group ACLs, firewall
  rule, upgrade stops/reuses the service, silent uninstall keeps data.
- Ingestion group-commit (25 ms/100-frame batches, one spool fsync,
  WAL NORMAL + checkpoint after sync): production ingest measured
  205 records/s on a slow VM disk vs 38/s before (see
  PERFORMANCE_REPORT.md).
- Windows CI workflow finalized (owner commits it as
  `.github/workflows/build-windows.yml`): tests fail-stop, PyInstaller,
  Inno Setup, silent install/service/UI/uninstall smoke, SHA-256,
  artifacts. **Build success is Not Verified until that workflow runs
  green on GitHub.**

## Known limitations
See `KNOWN_LIMITATIONS.md`. In short: live Avaya UAT, clean-Windows
install/upgrade/uninstall, signing/SmartScreen, and named-pipe ACL on
real Windows are Not Verified yet; manual update check and column
chooser are not implemented; official contact details await the owner.
