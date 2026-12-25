# Performance Report — measured 2026-12-25, Linux VM (not Windows lab)

Method: `tools/benchmark.py` on a real disk (fsync 26 ms on this VM —
slower than a local Windows SSD; re-measure on Windows reference
hardware before public release). Production ingest = real pipeline
(spool fsync group-commit + SQLite WAL NORMAL + checkpoint after WAL
sync), 2,000 records. The 1M dataset is bulk-seeded (synchronous OFF,
labelled as such in the tool) for query/export measurement only;
p95 after warm-up, repeats as noted.

## Production ingestion (target: 100 records/s sustained)

| Path | Measured |
|---|---|
| Before RC (per-record spool fsync + FULL + checkpoint fsync) | 38–52 records/s — **below target** |
| RC group-commit (25 ms/100-frame batches, ADR-013) | **194–224 records/s** (two runs) |

The 0.9.0 figure of 2,363/s was measured on tmpfs where fsync is
free and is withdrawn.

## 1,000,000 records (DB 1,527.5 MB incl. raw payloads + indexes)

| Measurement | p95 | Reference target | Verdict |
|---|---|---|---|
| First page (50) | 1.31 ms | ≤500 ms | Pass |
| Deep page 10,000 (offset ~500k) | 9.43 ms | — (was 111,570 ms before deferred-join fix) | Fixed |
| Extension exact filter | 45.72 ms | ≤500 ms (exact+date) | Pass (was 669.97 ms with EXISTS) |
| Phone contains | 890.66 ms | ≤2,000 ms (with date) | Pass |
| Phone contains + 1-month date range | 890.28 ms | ≤2,000 ms | Pass |
| Summary (same filter) | 169.11 ms | ≤2,000 ms | Pass |
| XLSX export 100,000 rows | 26.52 s, 4.9 MB file | ≤90 s | Pass |
| Phone contains during concurrent ingestion | 1,031.95 ms | stability, no failure | Pass |
| Peak RSS (benchmark process, incl. 256 MiB seed cache) | 338.5 MB | service ≤200 / UI ≤350 MiB steady-state | Not directly comparable — measure service/UI on Windows |

Bulk seed rate was 1,014 records/s (synchronous OFF, seeding only —
not a production ingest claim). DB size is dominated by retained raw
payloads and indexes; optional retention is available, off by default.

Not measured: Windows reference hardware, cold start, GUI cancel
latency, PDF 1,000 rows timing on Windows, 24h soak, service/UI
steady-state memory. All remain Not Verified for v1.0.0.
