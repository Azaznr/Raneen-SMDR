"""Ingestion pipeline: frame -> durable spool -> parse -> SQLite.

Group commit: frames are queued (bounded, so TCP backpressure applies
when full) and a worker flushes batches of up to 100 frames or 25 ms:
spool appends, ONE spool fsync, DB ingest, and the spool checkpoint
advances only after a WAL sync. Per-record fsync measured 38 records/s
on a slow disk (26 ms/fsync), below the 100/s reference target; group
commit keeps the same crash semantics (process crash replays the
spool, UUID-idempotent) with a bounded power-loss window of one batch
window for frames not yet flushed. See PERFORMANCE_REPORT.md.
"""
from __future__ import annotations

import queue
import shutil
import threading
import os

from .db import Database
from .timeutil import utc_now
from .parser import PARSER_VERSION, PROFILE, ParseResult, parse_record
from .spool import Spool

CHECKPOINT_EVERY = 50  # frames between WAL sync + checkpoint advance
BATCH_MAX = 100
BATCH_WINDOW_S = 0.025
QUEUE_MAX = 10000


class Pipeline:
    def __init__(self, db: Database, spool: Spool, source_id: int,
                 pbx_timezone: str = "Asia/Riyadh"):
        self.db, self.spool = db, spool
        self.source_id, self.pbx_timezone = source_id, pbx_timezone
        self.session_id: int | None = None
        self._since_checkpoint = 0
        self._process_lock = threading.Lock()
        self._queue: queue.Queue = queue.Queue(maxsize=QUEUE_MAX)
        self.counters = {"accepted": 0, "quarantined": 0,
                         "suspected_repeat": 0, "failed": 0}
        self.last_error: str | None = None
        self._worker = threading.Thread(target=self._run, daemon=True,
                                        name="smdr-pipeline")
        self._worker.start()

    # -- intake -------------------------------------------------------------
    def on_frame(self, payload: bytes, peer_ip: str,
                 force_quarantine: bool = False) -> str:
        """Queue a frame; blocks when the queue is full (backpressure
        propagates to the TCP receive buffer instead of dropping)."""
        self._queue.put((payload, utc_now(), force_quarantine, None))
        return "queued"

    def flush(self, timeout: float = 60.0) -> bool:
        """Wait until every queued frame is spooled, ingested, and the
        checkpoint is current. Returns False on timeout instead of
        silently pretending the commit completed."""
        done = threading.Event()
        self._queue.put((None, None, False, done))
        return done.wait(timeout=timeout)

    def close(self):
        self.flush()
        self._queue.put(None)

    # -- worker ---------------------------------------------------------------
    def _run(self):
        while True:
            first = self._queue.get()
            if first is None:
                return
            batch, barriers = [], []
            item = first
            stop_after_batch = False
            while True:
                if item is None:
                    # Close sentinel consumed mid-batch: finish this
                    # batch, then exit instead of looping forever.
                    stop_after_batch = True
                    break
                payload, received, force_q, barrier = item
                if barrier is not None:
                    barriers.append(barrier)
                    break
                batch.append((payload, received, force_q))
                if len(batch) >= BATCH_MAX:
                    break
                try:
                    item = self._queue.get(timeout=BATCH_WINDOW_S)
                except queue.Empty:
                    break
            try:
                if batch:
                    self._commit_batch(batch)
                if barriers:
                    with self._process_lock:
                        if self._since_checkpoint:
                            self._advance_checkpoint()
            except Exception as exc:  # never kill the worker silently
                self.counters["failed"] += len(batch)
                self.last_error = f"INGEST_FAILED: {type(exc).__name__}"
            finally:
                for barrier in barriers:
                    barrier.set()
            if stop_after_batch:
                return

    def _commit_batch(self, batch):
        with self._process_lock:
            entries = []
            for payload, received, force_q in batch:
                spool_uuid = self.spool.append(payload, received,
                                               fsync=False)
                entries.append((spool_uuid, received, payload, force_q))
            self.spool.sync()  # one fsync makes the whole batch durable
            for spool_uuid, received, payload, force_q in entries:
                state = self._process(spool_uuid, received, payload,
                                      force_q)
                if state in self.counters:
                    self.counters[state] += 1
                if state == "suspected_repeat":
                    self.counters["accepted"] += 1
                self._since_checkpoint += 1
                if self._since_checkpoint >= CHECKPOINT_EVERY:
                    self._advance_checkpoint()

    def _advance_checkpoint(self):
        # DB must be durable before the checkpoint may pass these
        # frames; until then replay re-ingests them (UUID-idempotent).
        self.db.sync()
        self.spool.set_checkpoint(self.spool.size())
        self._since_checkpoint = 0
        self.spool.compact_if_drained()

    def _process(self, spool_uuid, received, payload,
                 force_quarantine) -> str:
        if force_quarantine:
            result = ParseResult(None, "TRUNCATED_OR_OVERSIZED_FRAME")
        else:
            result = parse_record(payload, self.pbx_timezone)
        outcome = self.db.ingest_frame(
            self.source_id, self.session_id, spool_uuid, received, payload,
            result, PARSER_VERSION, PROFILE)
        return outcome["state"]

    def replay_pending(self) -> int:
        """Crash recovery: re-ingest spooled frames past the checkpoint."""
        with self._process_lock:
            count = 0
            offset = self.spool.checkpoint()
            last_offset = offset
            for next_offset, spool_uuid, received, payload in \
                    self.spool.read_from(offset):
                self._process(spool_uuid, received, payload, False)
                last_offset = next_offset
                count += 1
            if count:
                self.db.sync()
                self.spool.set_checkpoint(last_offset)
            self.spool.compact_if_drained()
            return count

    def disk_status(self, path: str) -> dict:
        usage = shutil.disk_usage(os.path.dirname(os.path.abspath(path))
                                  if os.path.dirname(path) else ".")
        return {"free_bytes": usage.free, "total_bytes": usage.total,
                "low": usage.free < 500 * 1024 * 1024,
                "spool_bytes": self.spool.size(),
                "queue_depth": self._queue.qsize()}
