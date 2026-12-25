# Performance Report — measured 2026-12-25, Linux VM

Method: tools/benchmark.py — real parser + DB ingest path, then
p50/p95 over 20 repeats. Not the Windows reference lab of the
engineering reference; treat as indicative, re-measure on Windows.

| Records | Ingest/s | DB MB | First page p95 | Extension filter p95 | Phone contains p95 | Summary p95 |
|---|---|---|---|---|---|---|
| 1,000 | 2,589 | 1.6 | 1.08 ms | 1.06 ms | 2.17 ms | 0.17 ms |
| 10,000 | 2,586 | 15.4 | 0.68 ms | 6.85 ms | 19.80 ms | 2.21 ms |
| 100,000 | 2,363 | 158.8 | 0.73 ms | 64.34 ms | 220.15 ms | 23.99 ms |
| 1,000,000 | not run | — | — | — | — | — |

Ingest throughput is ~23x the 100 records/s reference target.
Phone-contains is a substring scan (no B-tree help); at 100k it is
220 ms p95, inside the 2 s target, but 1M must be measured before
claiming the target. DB size is dominated by retained raw payloads
and indexes — retention policy is available, off by default.
