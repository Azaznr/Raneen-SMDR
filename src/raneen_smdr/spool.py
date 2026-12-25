"""Durable ingestion spool.

Append-only file of framed entries:
  magic(4) | length(uint32 LE) | uuid(16) | received_utc(27 ascii) |
  payload | sha256(32)
Each append is flushed + fsynced before the frame is considered durable.
A checkpoint file (atomic replace) records the byte offset already
committed to SQLite; replay after a crash re-ingests from the checkpoint
and DB idempotency on spool_uuid prevents duplicates.
"""
from __future__ import annotations

import hashlib
import os
import struct
import threading
import uuid as uuid_mod

MAGIC = b"RSM1"
_HEADER = struct.Struct("<4sI16s27s")
MAX_SPOOL_BYTES = 256 * 1024 * 1024


class SpoolFull(RuntimeError):
    pass


class Spool:
    def __init__(self, directory: str, max_bytes: int = MAX_SPOOL_BYTES):
        self.dir = directory
        self.max_bytes = max_bytes
        os.makedirs(directory, exist_ok=True)
        self.path = os.path.join(directory, "spool.bin")
        self.checkpoint_path = os.path.join(directory, "spool.checkpoint")
        self._lock = threading.Lock()
        if not os.path.exists(self.path):
            open(self.path, "ab").close()

    def size(self) -> int:
        return os.path.getsize(self.path)

    def append(self, payload: bytes, received_utc: str,
               spool_uuid: str | None = None, fsync: bool = True) -> str:
        spool_uuid = spool_uuid or uuid_mod.uuid4().hex
        entry = (_HEADER.pack(MAGIC, len(payload),
                              uuid_mod.UUID(spool_uuid).bytes,
                              received_utc.encode()[:27].ljust(27, b" "))
                 + payload + hashlib.sha256(payload).digest())
        with self._lock:
            if self.size() + len(entry) > self.max_bytes:
                raise SpoolFull("spool capacity reached; refusing new frames")
            with open(self.path, "ab") as fh:
                fh.write(entry)
                fh.flush()
                if fsync:
                    os.fsync(fh.fileno())
        return spool_uuid

    def sync(self):
        """fsync the spool file (group-commit point for batched appends)."""
        with self._lock:
            with open(self.path, "ab") as fh:
                fh.flush()
                os.fsync(fh.fileno())

    def checkpoint(self) -> int:
        try:
            return int(open(self.checkpoint_path).read().strip() or 0)
        except (OSError, ValueError):
            return 0

    def set_checkpoint(self, offset: int):
        tmp = self.checkpoint_path + ".tmp"
        with open(tmp, "w") as fh:
            fh.write(str(offset))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, self.checkpoint_path)

    def read_from(self, offset: int):
        """Yield (next_offset, spool_uuid, received_utc, payload).
        Stops cleanly at a torn tail entry (crash mid-append)."""
        with open(self.path, "rb") as fh:
            fh.seek(offset)
            while True:
                start = fh.tell()
                header = fh.read(_HEADER.size)
                if len(header) < _HEADER.size:
                    return
                magic, length, raw_uuid, raw_ts = _HEADER.unpack(header)
                if magic != MAGIC or length > 1024 * 1024:
                    return  # corrupt tail; caller logs degraded state
                payload = fh.read(length)
                digest = fh.read(32)
                if len(payload) < length or len(digest) < 32:
                    return
                if hashlib.sha256(payload).digest() != digest:
                    return
                yield (fh.tell(), uuid_mod.UUID(bytes=raw_uuid).hex,
                       raw_ts.decode().strip(), payload)

    def compact_if_drained(self):
        """Truncate when everything is committed (checkpoint == size)."""
        with self._lock:
            if self.checkpoint() >= self.size() and self.size() > 0:
                with open(self.path, "wb") as fh:
                    fh.flush()
                    os.fsync(fh.fileno())
                self.set_checkpoint(0)
