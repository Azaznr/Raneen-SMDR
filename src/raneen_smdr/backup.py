"""Backup restore with validation, pre-restore snapshot, and rollback."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sqlite3

from .db import SCHEMA_VERSION, Database


def validate_backup(path: str) -> tuple[bool, str]:
    if not os.path.isfile(path):
        return False, "FILE_NOT_FOUND"
    manifest_path = path + ".manifest.json"
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path, encoding="utf-8") as fh:
                manifest = json.load(fh)
            hasher = hashlib.sha256()
            with open(path, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    hasher.update(chunk)
            digest = hasher.hexdigest()
            if manifest.get("sha256") != digest:
                return False, "CHECKSUM_MISMATCH"
            if manifest.get("schema_version", 0) > SCHEMA_VERSION:
                return False, "SCHEMA_TOO_NEW"
        except (ValueError, OSError):
            return False, "BAD_MANIFEST"
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {r[0] for r in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.Error:
        return False, "NOT_A_DATABASE"
    if integrity != "ok":
        return False, "INTEGRITY_FAILED"
    required = {"call_legs", "raw_records", "app_account", "settings"}
    if not required.issubset(tables):
        return False, "SCHEMA_MISMATCH"
    return True, "ok"


def restore_database(core, path: str) -> tuple[bool, str]:
    """Stop collector, drain and checkpoint the spool (so replay
    cannot resurrect records the restored DB does not contain),
    snapshot current DB, swap, verify, rollback on failure."""
    ok, message = validate_backup(path)
    if not ok:
        return False, message
    db_path = core.db.path
    rollback_path = db_path + ".rollback"
    was_running = core.collector is not None
    if was_running:
        core.collector.stop(timeout=5)
        core.collector = None
    if getattr(core, "pipeline", None):
        # Drain queued frames and mark the spool fully committed, so
        # replay after the swap cannot resurrect records that the
        # restored (older) database intentionally does not contain.
        core.pipeline.flush()
        core.spool.set_checkpoint(core.spool.size())
        core.spool.compact_if_drained()
    try:
        core.db.backup_to(rollback_path)
        core.db.close()
        for suffix in ("-wal", "-shm"):
            if os.path.exists(db_path + suffix):
                os.remove(db_path + suffix)
        shutil.copyfile(path, db_path)
        core.db = Database(db_path)
        if core.db.integrity_check() != "ok":
            raise RuntimeError("integrity check failed after restore")
        core.auth.db = core.db
        core.config = {**core.config,
                       **(core.db.get_setting("config", {}) or {})}
        core.db.log_event("warning", "DATABASE_RESTORED")
        if core.config.get("configured") and core.config.get("pbx_ip"):
            core._start_collector(core.config)
        return True, "restored"
    except Exception as exc:
        try:
            core.db.close()
        except Exception:
            pass
        if os.path.exists(rollback_path):
            shutil.copyfile(rollback_path, db_path)
        core.db = Database(db_path)
        core.auth.db = core.db
        if core.config.get("configured") and core.config.get("pbx_ip"):
            core._start_collector(core.config)
        return False, f"RESTORE_FAILED_ROLLED_BACK: {type(exc).__name__}"
