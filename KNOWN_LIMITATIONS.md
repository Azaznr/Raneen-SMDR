# Known Limitations — 0.9.0 pre-release

- Not public-ready: Windows installer build, clean-Windows install,
  upgrade/uninstall, service reboot/logout survival, named-pipe ACL,
  and Authenticode signing are unverified. Unsigned builds are
  internal trials only (SmartScreen warning expected).
- Live Avaya IP Office UAT not performed for this product; parser is
  based on documented field layout + reviewed Hub knowledge +
  synthetic fixtures. Supported Avaya versions are not yet declared.
- 1M-record benchmark and 24h soak not run.
- Manual update check (FR-16) and table column chooser (FR-18) not
  implemented. Contact tab has no official email/website until the
  owner supplies them (none invented).
- SQLite not encrypted at rest; SMDR transport is plaintext.
- Grouping of call legs is probable/ambiguous only; counts are always
  SMDR records, never unique calls.
- Records missed while the collector/network/PBX buffer is down may
  be unrecoverable; the app warns via status, it cannot invent them.
