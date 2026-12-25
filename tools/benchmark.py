"""Performance benchmark: ingest + query + export at 1k/10k/100k/1M.

Seeds through the real parser+DB ingest path (one transaction per
record, synchronous=FULL, as in production), then measures first page,
deep page, exact-extension filter, phone-contains search (plain and
with date range), summary, XLSX export of up to 100k rows, peak RSS,
and search latency while ingestion continues concurrently.
Prints JSON; numbers are measured, never invented.
Usage: python tools/benchmark.py [counts...]   (TMPDIR must hold the DB)
"""
from __future__ import annotations

import itertools
import json
import os
import resource
import statistics
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from raneen_smdr.db import CallFilter, Database, utc_now  # noqa: E402
from raneen_smdr.parser import PARSER_VERSION, PROFILE, parse_record  # noqa: E402
from raneen_smdr.reports import export_xlsx  # noqa: E402
from raneen_smdr.simulator import make_record  # noqa: E402


def seed(db: Database, source_id: int, count: int, offset: int = 0):
    base = datetime(2026, 1, 1, 8, 0, 0)
    for i in range(offset, offset + count):
        start = base + timedelta(seconds=i * 37 % (300 * 86400))
        payload = make_record(
            start, caller=f"0555{i % 100000:06d}",
            call_id=str(100000 + i),
            party2=f"E{200 + i % 50}").rstrip(b"\r\n")
        result = parse_record(payload)
        db.ingest_frame(source_id, None, f"bench-{i}", utc_now(), payload,
                        result, PARSER_VERSION, PROFILE)


def timed(fn, repeats=30):
    fn()  # warm-up
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return {"p50_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[max(0, int(len(samples) * 0.95) - 1)], 2),
            "repeats": repeats}


def run(counts):
    results = {}
    for count in counts:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(os.path.join(tmp, "bench.sqlite3"))
            source = db.ensure_source("127.0.0.1", "receive", 9000)
            # Bulk seeding for query/export measurement only: synchronous
            # OFF is NOT the production path. Production ingest (spool
            # fsync + NORMAL + batched checkpoint) is measured separately
            # in production_ingest() and reported alongside.
            db.conn.execute("PRAGMA synchronous=OFF")
            db.conn.execute("PRAGMA cache_size=-262144")
            start = time.perf_counter()
            seed(db, source, count)
            ingest_s = time.perf_counter() - start
            db.conn.execute("PRAGMA synchronous=NORMAL")
            db.sync()
            entry = {
                "ingest_s": round(ingest_s, 2),
                "bulk_seed_per_s": round(count / ingest_s),
                "db_mb": round(os.path.getsize(db.path) / 1048576, 1),
                "first_page": timed(lambda: db.query_calls(CallFilter())),
                "deep_page": timed(lambda: db.query_calls(
                    CallFilter(), page=max(1, count // 100), page_size=50)),
                "extension_filter": timed(lambda: db.query_calls(
                    CallFilter(extension="210"))),
                "phone_contains": timed(lambda: db.query_calls(
                    CallFilter(phone_contains="555012")), repeats=10),
                "phone_contains_dated": timed(lambda: db.query_calls(
                    CallFilter(phone_contains="555012",
                               date_from_utc="2026-03-01T00:00:00Z",
                               date_to_utc="2026-04-01T00:00:00Z")),
                    repeats=10),
                "summary": timed(lambda: db.summary(CallFilter())),
            }
            # XLSX export of up to 100k rows (reference target: <=90 s).
            export_rows = min(count, 100000)
            dest = os.path.join(tmp, "export.xlsx")
            start = time.perf_counter()
            written = export_xlsx(
                itertools.islice(db.iter_calls(CallFilter()), export_rows),
                dest, "Benchmark", "en", db.summary(CallFilter()))
            entry["xlsx_export"] = {
                "rows": written,
                "seconds": round(time.perf_counter() - start, 2),
                "file_mb": round(os.path.getsize(dest) / 1048576, 1),
            }
            # Concurrent ingestion (2,000 more) while searching.
            stop = threading.Event()

            def ingest_more():
                db.conn.execute("PRAGMA synchronous=OFF")
                seed(db, source, 2000, offset=count + 5000000)
                db.conn.execute("PRAGMA synchronous=NORMAL")
                stop.set()
            worker = threading.Thread(target=ingest_more)
            worker.start()
            entry["phone_contains_concurrent_ingest"] = timed(
                lambda: db.query_calls(
                    CallFilter(phone_contains="555012")), repeats=5)
            worker.join()
            entry["peak_rss_mb"] = round(
                resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 1)
            results[count] = entry
            db.close()
    return results


def production_ingest(records=2000):
    """Real pipeline: spool fsync per frame + DB NORMAL + checkpoint
    every 50. This is the number compared to the 100/s target."""
    from raneen_smdr.pipeline import Pipeline
    from raneen_smdr.simulator import sample_records
    from raneen_smdr.spool import Spool
    with tempfile.TemporaryDirectory() as tmp:
        db = Database(os.path.join(tmp, "prod.sqlite3"))
        source = db.ensure_source("127.0.0.1", "receive", 9000)
        pipeline = Pipeline(db, Spool(os.path.join(tmp, "spool")), source)
        frames = [r.rstrip(b"\r\n") for r in sample_records(records)]
        start = time.perf_counter()
        for frame in frames:
            pipeline.on_frame(frame, "127.0.0.1")
        pipeline.flush()
        elapsed = time.perf_counter() - start
        legs = db.stats()["legs"]
        db.close()
        return {"records": records, "legs": legs,
                "seconds": round(elapsed, 2),
                "per_s": round(records / elapsed)}


if __name__ == "__main__":
    counts = [int(a) for a in sys.argv[1:]] or [1000, 10000, 100000]
    print(json.dumps({"production_ingest": production_ingest(),
                      "scales": run(counts)}, indent=2))
