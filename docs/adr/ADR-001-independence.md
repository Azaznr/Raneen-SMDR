# ADR-001 Independence from Raneen Hub and TarmizCore
Status: accepted. Separate repo, DB, service, release cycle. No
activation, SDK, heartbeat, or API to either product. Parser knowledge
was reviewed from Hub code and reimplemented independently; no Hub
code or packages are imported (enforced by test).
