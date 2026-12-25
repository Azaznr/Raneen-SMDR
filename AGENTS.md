# AGENTS.md — Raneen SMDR

- Independent product: never add runtime dependencies on Raneen Hub,
  TarmizCore, activation, telemetry, or cloud services.
- One row = one SMDR record/leg. Never label counts as unique calls.
  Connected time never proves a human answered.
- Call ID is never unique. Never delete a possibly-valid leg.
  Byte-identical repeats are kept and flagged, not dropped.
- Unknown metrics show Unknown/Not Available, never invented values.
- GUI never opens SQLite directly; service core owns data via local IPC.
- No raw JSON, no stacked unrelated sections: Call Logs + Settings only.
- Astryx design language (semantic tokens, 4px spacing) in Qt styles;
  Arabic RTL / English LTR; Western tabular numerals.
- Version honesty: no public-ready 1.0.0 claim without Windows build,
  signing, clean-install, and live Avaya evidence.
- No customer records, secrets, or real numbers in Git or fixtures.
