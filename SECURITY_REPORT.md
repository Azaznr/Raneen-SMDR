# Security Report — 0.9.0 pre-release

Implemented: Argon2id password hashing (PBKDF2 fallback documented in
ADR-012), 12-char minimum + common-password rejection, login lockout
with progressive delay, 256-bit in-memory session tokens with idle
expiry, source-IP allowlist in Receive mode, frame size bounds,
parameterized SQL everywhere, LIKE escaping, spreadsheet
formula-injection neutralization, redacted diagnostics (no numbers/
names/raw), IPC request size cap + protocol version check, no stack
traces in IPC errors, backup checksum manifest + integrity validation
+ rollback, no telemetry/analytics/tracking, no outbound connections
except optional Connect-mode TCP to the configured PBX.

Honest limits: SMDR itself is plaintext TCP (use trusted LAN/VLAN);
IP allowlist is not cryptographic authentication; SQLite is not
encrypted at rest (relies on NTFS ACL + customer BitLocker policy);
Windows named-pipe ACL and service-account hardening are coded/
scripted but NOT verified on Windows; dependency vulnerability scan
and SBOM generation are release-pipeline steps not yet run.
