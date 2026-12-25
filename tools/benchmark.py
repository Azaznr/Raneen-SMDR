"""Performance benchmark: ingest + query at 1k/10k/100k/1M records.

Bulk-seeds through the real parser+DB ingest path in transactions,
then measures first-page query, exact-extension filter, phone-contains
search, and summary. Prints JSON; numbers are measured, never invented.
Usage: python tools/benchmark.py [counts...]
"""
from __future__ import annotations

import json
import os
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from raneen_smdr.db import CallFilter, Database, utc_now  # noqa: E402
from raneen_smdr.parser import PARSER_VERSION, PROFILE, parse_record  # noqa: E402
from raneen_smdr.simulator import make_record  # noqa: E402


def seed(db: Database, source_id: int, count: int):
    base = datetime(2026, 1, 1, 8, 0, 0)
    for i in range(count):
        start = base + timedelta(seconds=i * 37 % (300 * 86400))
        payload = make_record(
            start, caller=f"0555{i % 100000:06d}",
            call_id=str(100000 + i),
            party2=f"E{200 + i % 50}").rstrip(b"\r\n")
        result = parse_record(payload)
        db.ingest_frame(source_id, None, f"bench-{i}", utc_now(), payload,
                        result, PARSER_VERSION, PROFILE)


def timed(fn, repeats=20):
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000)
    samples.sort()
    return {"p50_ms": round(statistics.median(samples), 2),
            "p95_ms": round(samples[int(len(samples) * 0.95) - 1], 2)}


def run(counts):
    results = {}
    for count in counts:
        with tempfile.TemporaryDirectory() as tmp:
            db = Database(os.path.join(tmp, "bench.sqlite3"))
            source = db.ensure_source("127.0.0.1", "receive", 9000)
            start = time.perf_counter()
            seed(db, source, count)
            ingest_s = time.perf_counter() - start
            results[count] = {
                "ingest_s": round(ingest_s, 2),
                "ingest_per_s": round(count / ingest_s),
                "db_mb": round(os.path.getsize(db.path) / 1048576, 1),
                "first_page": timed(lambda: db.query_calls(CallFilter())),
                "extension_filter": timed(lambda: db.query_calls(
                    CallFilter(extension="210"))),
                "phone_contains": timed(lambda: db.query_calls(
                    CallFilter(phone_contains="555012"))),
                "summary": timed(lambda: db.summary(CallFilter())),
            }
            db.close()
    return results


if __name__ == "__main__":
    counts = [int(a) for a in sys.argv[1:]] or [1000, 10000, 100000]
    print(json.dumps(run(counts), indent=2))
