"""Ingestion pipeline: frame -> durable spool -> parse -> SQLite.

The spool append (fsync) happens before parsing, so a crash between
receive and commit replays from the checkpoint; DB idempotency on
spool_uuid makes replay exactly-once locally.
"""
from __future__ import annotations

import os
import shutil
import threading

from .db import Database, utc_now
from .parser import PARSER_VERSION, PROFILE, ParseResult, parse_record
from .spool import Spool


class Pipeline:
    def __init__(self, db: Database, spool: Spool, source_id: int,
                 pbx_timezone: str = "Asia/Riyadh"):
        self.db, self.spool = db, spool
        self.source_id, self.pbx_timezone = source_id, pbx_timezone
        self._lock = threading.Lock()
        self.session_id: int | None = None

    def on_frame(self, payload: bytes, peer_ip: str,
                 force_quarantine: bool = False) -> str:
        received = utc_now()
        with self._lock:  # serialize append+commit+checkpoint (single writer)
            spool_uuid = self.spool.append(payload, received)
            return self._process(spool_uuid, received, payload,
                                 force_quarantine, advance_checkpoint=True)

    def _process(self, spool_uuid, received, payload, force_quarantine,
                 advance_checkpoint: bool) -> str:
        if force_quarantine:
            result = ParseResult(None, "TRUNCATED_OR_OVERSIZED_FRAME")
        else:
            result = parse_record(payload, self.pbx_timezone)
        outcome = self.db.ingest_frame(
            self.source_id, self.session_id, spool_uuid, received, payload,
            result, PARSER_VERSION, PROFILE)
        if advance_checkpoint:
            self.spool.set_checkpoint(self.spool.size())
        return outcome["state"]

    def replay_pending(self) -> int:
        """Crash recovery: re-ingest spooled frames past the checkpoint."""
        count = 0
        offset = self.spool.checkpoint()
        for next_offset, spool_uuid, received, payload in \
                self.spool.read_from(offset):
            self._process(spool_uuid, received, payload, False,
                          advance_checkpoint=False)
            self.spool.set_checkpoint(next_offset)
            count += 1
        self.spool.compact_if_drained()
        return count

    def disk_status(self, path: str) -> dict:
        usage = shutil.disk_usage(os.path.dirname(os.path.abspath(path))
                                  if os.path.dirname(path) else ".")
        return {"free_bytes": usage.free, "total_bytes": usage.total,
                "low": usage.free < 500 * 1024 * 1024,
                "spool_bytes": self.spool.size()}
