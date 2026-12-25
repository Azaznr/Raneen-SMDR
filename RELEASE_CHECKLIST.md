# Release Checklist — gates before any public v1.0.0

- [ ] Owner commits docs/build-windows-workflow.yml as
      .github/workflows/build-windows.yml; CI build green; installer
      RaneenSMDR-Setup-v0.9.1-rc.2-x64.exe produced from exact commit
      (zipball of github.sha, not a branch tip)
- [ ] Clean Windows 11 VM: install without Python, setup, first record
- [ ] Service survives UI close, logout, reboot; recovery actions work
- [ ] Upgrade preserves data/settings/account; uninstall preserves data
- [ ] Firewall rule verified on Windows (program-scoped,
      private/domain; PBX-IP scoping if owner requires it)
- [ ] Named-pipe ACL verified (remote denied, unauthorized local denied)
- [ ] Live Avaya UAT per declared version: Receive + Connect, internal/
      incoming/outgoing, transfer, voicemail, buffer replay
- [x] 1M-record benchmark measured (Linux VM, see PERFORMANCE_REPORT)
- [ ] 1M benchmark + 24h soak repeated on Windows reference hardware
- [ ] Authenticode signing + timestamp; SHA-256 published after signing
- [ ] SBOM + dependency scan + third-party notices reviewed
- [ ] Official publisher name, support email, website supplied by owner
- [ ] Arabic PDF visual QA, RTL/LTR, DPI 100-200%
- [ ] Owner approval to publish
