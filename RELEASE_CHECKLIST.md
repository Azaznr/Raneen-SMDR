# Release Checklist — gates before any public v1.0.0

- [ ] Windows CI build green; installer produced from exact commit
- [ ] Clean Windows 11 VM: install without Python, setup, first record
- [ ] Service survives UI close, logout, reboot; recovery actions work
- [ ] Upgrade preserves data/settings/account; uninstall preserves data
- [ ] Firewall rule scoped to PBX IP, private/domain profiles only
- [ ] Named-pipe ACL verified (remote denied, unauthorized local denied)
- [ ] Live Avaya UAT per declared version: Receive + Connect, internal/
      incoming/outgoing, transfer, voicemail, buffer replay
- [ ] 1M-record benchmark + soak on Windows reference hardware
- [ ] Authenticode signing + timestamp; SHA-256 published after signing
- [ ] SBOM + dependency scan + third-party notices reviewed
- [ ] Official publisher name, support email, website supplied by owner
- [ ] Arabic PDF visual QA, RTL/LTR, DPI 100-200%
- [ ] Owner approval to publish
