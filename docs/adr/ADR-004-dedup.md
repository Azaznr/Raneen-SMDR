# ADR-004 Deduplication
Status: accepted. Local idempotency by spool UUID (exactly-once after
crash replay). Byte-identical repeats within 24h are kept, flagged
suspected_repeat, and linked via replay_of; never auto-deleted,
because SMDR has no globally unique record id.
