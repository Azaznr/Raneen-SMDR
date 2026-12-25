# ADR-013 Ingestion group-commit + WAL NORMAL
Status: accepted (0.9.1-rc.2).

Measured on a real disk (26 ms/fsync VM): per-record spool fsync +
SQLite synchronous=FULL + per-record checkpoint fsync = 38-52
records/s, below the 100/s reference target. The earlier 2,363/s
figure was tmpfs, where fsync is free, and is withdrawn.

Decision: bounded queue (10,000, TCP backpressure) + worker batches
of up to 100 frames / 25 ms; spool appends then ONE spool fsync;
SQLite WAL synchronous=NORMAL; spool checkpoint advances only after
PRAGMA wal_checkpoint(FULL) (every 50 frames / flush / shutdown).

Semantics: process crash replays the spool exactly-once (UUID).
Power loss may lose at most the unflushed batch window (<=25 ms of
frames not yet spool-fsynced); frames already flushed replay from
the spool even if the DB commit was lost, because the checkpoint
never passes un-synced DB state. Production ingest after the change:
205 records/s on the same slow disk (2,000 records, real pipeline).
