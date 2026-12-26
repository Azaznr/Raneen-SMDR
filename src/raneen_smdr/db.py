"""SQLite persistence: WAL, numbered migrations, single-writer repository.

Schema follows engineering reference section 6.2. One row in call_legs is
one accepted SMDR record/leg. Raw payloads are retained for audit/replay.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import uuid
from dataclasses import dataclass, field

SCHEMA_VERSION = 1

_MIGRATION_1 = """
CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, applied_utc TEXT NOT NULL);
CREATE TABLE pbx_sources (
  id INTEGER PRIMARY KEY, label TEXT NOT NULL,
  identity_uuid TEXT NOT NULL UNIQUE, ip TEXT NOT NULL,
  mode TEXT NOT NULL CHECK(mode IN ('receive','connect')),
  port INTEGER NOT NULL CHECK(port BETWEEN 1 AND 65535),
  bind_ip TEXT, pbx_timezone TEXT NOT NULL DEFAULT 'Asia/Riyadh',
  active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
  created_utc TEXT NOT NULL);
CREATE UNIQUE INDEX one_active_source ON pbx_sources(active) WHERE active=1;
CREATE TABLE ingest_sessions (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES pbx_sources(id),
  started_utc TEXT NOT NULL, ended_utc TEXT, peer_ip TEXT, end_reason TEXT);
CREATE TABLE raw_records (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES pbx_sources(id),
  session_id INTEGER REFERENCES ingest_sessions(id),
  spool_uuid TEXT NOT NULL UNIQUE, received_utc TEXT NOT NULL,
  payload BLOB NOT NULL, sha256 TEXT NOT NULL,
  parser_version TEXT NOT NULL, profile TEXT, field_count INTEGER,
  parse_state TEXT NOT NULL CHECK(parse_state IN
    ('pending','accepted','quarantined','suspected_repeat')),
  error_code TEXT, replay_of INTEGER REFERENCES raw_records(id));
CREATE INDEX raw_source_hash ON raw_records(source_id,sha256,received_utc);
CREATE INDEX raw_state_time ON raw_records(parse_state,received_utc);
CREATE TABLE call_groups (
  id INTEGER PRIMARY KEY,
  source_id INTEGER NOT NULL REFERENCES pbx_sources(id),
  pbx_call_id TEXT NOT NULL, first_start_utc TEXT, last_record_utc TEXT,
  confidence TEXT NOT NULL CHECK(confidence IN ('probable','ambiguous')),
  group_state TEXT NOT NULL CHECK(group_state IN
    ('open','closed_hint','incomplete','ambiguous')));
CREATE INDEX group_lookup ON call_groups(source_id,pbx_call_id,first_start_utc);
CREATE TABLE call_legs (
  id INTEGER PRIMARY KEY,
  raw_id INTEGER NOT NULL UNIQUE REFERENCES raw_records(id),
  source_id INTEGER NOT NULL REFERENCES pbx_sources(id),
  group_id INTEGER REFERENCES call_groups(id),
  pbx_call_id TEXT NOT NULL,
  continuation INTEGER CHECK(continuation IN (0,1)),
  start_original TEXT NOT NULL, start_utc TEXT,
  record_time_original TEXT, record_utc TEXT,
  time_quality TEXT NOT NULL CHECK(time_quality IN
    ('verified','ambiguous','unresolved')),
  connected_s INTEGER CHECK(connected_s>=0), ring_s INTEGER CHECK(ring_s>=0),
  hold_s INTEGER CHECK(hold_s>=0), park_s INTEGER CHECK(park_s>=0),
  caller TEXT, called TEXT, dialed TEXT, direction_raw TEXT,
  is_internal INTEGER,
  direction TEXT NOT NULL CHECK(direction IN
    ('incoming','outgoing','internal','unknown')),
  status TEXT NOT NULL CHECK(status IN ('connected','not_connected','unknown')),
  party1_device TEXT, party1_name TEXT, party2_device TEXT, party2_name TEXT,
  extra_json TEXT, quality_flags TEXT NOT NULL DEFAULT '[]');
CREATE INDEX leg_time ON call_legs(start_utc DESC,id DESC);
CREATE INDEX leg_dir_time ON call_legs(direction,start_utc DESC,id DESC);
CREATE INDEX leg_status_time ON call_legs(status,start_utc DESC,id DESC);
CREATE INDEX leg_duration ON call_legs(connected_s,id);
CREATE INDEX leg_call_id ON call_legs(source_id,pbx_call_id);
CREATE INDEX leg_group ON call_legs(group_id);
CREATE TABLE leg_numbers (
  leg_id INTEGER NOT NULL REFERENCES call_legs(id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK(role IN
    ('caller','called','dialed','party1_ext','party2_ext','external_target')),
  original TEXT NOT NULL, normalized TEXT NOT NULL,
  is_extension INTEGER NOT NULL CHECK(is_extension IN (0,1)),
  PRIMARY KEY(leg_id,role,normalized));
CREATE INDEX number_exact ON leg_numbers(normalized,leg_id);
CREATE INDEX number_extension ON leg_numbers(is_extension,normalized,leg_id);
CREATE TABLE app_account (
  id INTEGER PRIMARY KEY CHECK(id=1), username TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL, changed_utc TEXT NOT NULL,
  failed_count INTEGER NOT NULL DEFAULT 0, locked_until_utc TEXT);
CREATE TABLE settings (
  key TEXT PRIMARY KEY, value_json TEXT NOT NULL,
  revision INTEGER NOT NULL, updated_utc TEXT NOT NULL);
CREATE TABLE events (
  id INTEGER PRIMARY KEY, event_utc TEXT NOT NULL, severity TEXT NOT NULL,
  code TEXT NOT NULL, details_redacted TEXT NOT NULL);
CREATE INDEX event_time ON events(event_utc);
"""

MIGRATIONS = {1: _MIGRATION_1}


# Re-exported for backwards compatibility; canonical home is timeutil.
from .timeutil import utc_now  # noqa: E402,F401


@dataclass
class CallFilter:
    extension: str = ""
    phone_contains: str = ""
    date_from_utc: str | None = None
    date_to_utc: str | None = None  # exclusive
    directions: tuple[str, ...] = ()
    statuses: tuple[str, ...] = ()
    min_connected_s: int | None = None
    max_connected_s: int | None = None
    include_unresolved_time: bool = True
    sort: str = "start_desc"  # allowlist below

    SORTS = {
        "start_desc": "l.start_utc DESC, l.id DESC",
        "start_asc": "l.start_utc ASC, l.id ASC",
        "duration_desc": "l.connected_s DESC, l.id DESC",
        "duration_asc": "l.connected_s ASC, l.id ASC",
    }


def _like_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class Database:
    """Single-writer repository. All SQL is parameterized."""

    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        self._lock = threading.RLock()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._pragmas()
        self._migrate()

    def _pragmas(self):
        c = self.conn
        c.execute("PRAGMA foreign_keys=ON")
        c.execute("PRAGMA busy_timeout=5000")
        if self.path != ":memory:":
            c.execute("PRAGMA journal_mode=WAL")
            # NORMAL + the fsynced spool is the durability design:
            # every frame is fsynced to the spool before DB ingest, and
            # the spool checkpoint only advances after sync() below, so
            # a power loss replays from the spool (UUID-idempotent)
            # instead of losing records. FULL cost ~3 fsyncs/record
            # and measured 52 records/s on a real disk (below the
            # 100/s reference target); see PERFORMANCE_REPORT.md.
            c.execute("PRAGMA synchronous=NORMAL")
            c.execute("PRAGMA cache_size=-65536")  # 64 MiB page cache

    def _migrate(self):
        with self._lock:
            exists = self.conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' "
                "AND name='schema_migrations'").fetchone()
            current = 0
            if exists:
                row = self.conn.execute(
                    "SELECT MAX(version) FROM schema_migrations").fetchone()
                current = row[0] or 0
            if current > SCHEMA_VERSION:
                raise RuntimeError(
                    f"database schema {current} newer than supported "
                    f"{SCHEMA_VERSION}; downgrade not supported")
            for version in sorted(MIGRATIONS):
                if version > current:
                    with self.conn:
                        self.conn.executescript(MIGRATIONS[version])
                        self.conn.execute(
                            "INSERT INTO schema_migrations VALUES (?,?)",
                            (version, utc_now()))

    def sync(self):
        """Force WAL contents into the DB file with fsync. The pipeline
        advances the spool checkpoint only after this returns."""
        with self._lock:
            self.conn.execute("PRAGMA wal_checkpoint(FULL)")

    def close(self):
        with self._lock:
            try:
                self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            except sqlite3.Error:
                pass
            self.conn.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # -- sources / sessions -------------------------------------------------
    def ensure_source(self, ip: str, mode: str, port: int,
                      bind_ip: str | None = None,
                      pbx_timezone: str = "Asia/Riyadh",
                      label: str = "Avaya IP Office") -> int:
        with self._lock, self.conn:
            row = self.conn.execute(
                "SELECT id FROM pbx_sources WHERE active=1").fetchone()
            if row:
                self.conn.execute(
                    "UPDATE pbx_sources SET ip=?,mode=?,port=?,bind_ip=?,"
                    "pbx_timezone=? WHERE id=?",
                    (ip, mode, port, bind_ip, pbx_timezone, row[0]))
                return row[0]
            cur = self.conn.execute(
                "INSERT INTO pbx_sources(label,identity_uuid,ip,mode,port,"
                "bind_ip,pbx_timezone,active,created_utc) VALUES (?,?,?,?,?,?,?,1,?)",
                (label, uuid.uuid4().hex, ip, mode, port, bind_ip,
                 pbx_timezone, utc_now()))
            return cur.lastrowid

    def active_source(self) -> dict | None:
        row = self.conn.execute(
            "SELECT * FROM pbx_sources WHERE active=1").fetchone()
        return dict(row) if row else None

    def start_session(self, source_id: int, peer_ip: str | None) -> int:
        with self._lock, self.conn:
            cur = self.conn.execute(
                "INSERT INTO ingest_sessions(source_id,started_utc,peer_ip) "
                "VALUES (?,?,?)", (source_id, utc_now(), peer_ip))
            return cur.lastrowid

    def end_session(self, session_id: int, reason: str):
        with self._lock, self.conn:
            self.conn.execute(
                "UPDATE ingest_sessions SET ended_utc=?,end_reason=? WHERE id=?",
                (utc_now(), reason, session_id))

    # -- ingest -------------------------------------------------------------
    def ingest_frame(self, source_id: int, session_id: int | None,
                     spool_uuid: str, received_utc: str, payload: bytes,
                     parse_result, parser_version: str, profile: str) -> dict:
        """Atomically store raw + leg. Idempotent on spool_uuid (local
        exactly-once). Byte-identical repeats within 24h are kept and
        flagged suspected_repeat, never silently deleted."""
        digest = hashlib.sha256(payload).hexdigest()
        with self._lock:
            existing = self.conn.execute(
                "SELECT id,parse_state FROM raw_records WHERE spool_uuid=?",
                (spool_uuid,)).fetchone()
            if existing:
                return {"raw_id": existing[0], "duplicate_uuid": True,
                        "state": existing[1]}
            with self.conn:
                replay_of = None
                state = "accepted" if parse_result.ok else "quarantined"
                if parse_result.ok:
                    dup = self.conn.execute(
                        "SELECT id FROM raw_records WHERE source_id=? AND "
                        "sha256=? AND received_utc>=datetime(?,'-24 hours') "
                        "ORDER BY id LIMIT 1",
                        (source_id, digest, received_utc)).fetchone()
                    if dup:
                        replay_of = dup[0]
                        state = "suspected_repeat"
                cur = self.conn.execute(
                    "INSERT INTO raw_records(source_id,session_id,spool_uuid,"
                    "received_utc,payload,sha256,parser_version,profile,"
                    "field_count,parse_state,error_code,replay_of) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                    (source_id, session_id, spool_uuid, received_utc, payload,
                     digest, parser_version, profile, parse_result.field_count,
                     state, parse_result.error_code, replay_of))
                raw_id = cur.lastrowid
                leg_id = None
                if parse_result.ok:
                    leg_id = self._insert_leg(raw_id, source_id, parse_result.leg)
            return {"raw_id": raw_id, "leg_id": leg_id, "state": state,
                    "duplicate_uuid": False, "replay_of": replay_of}

    def _insert_leg(self, raw_id: int, source_id: int, leg) -> int:
        group_id = self._correlate(source_id, leg)
        cur = self.conn.execute(
            "INSERT INTO call_legs(raw_id,source_id,group_id,pbx_call_id,"
            "continuation,start_original,start_utc,record_time_original,"
            "record_utc,time_quality,connected_s,ring_s,hold_s,park_s,caller,"
            "called,dialed,direction_raw,is_internal,direction,status,"
            "party1_device,party1_name,party2_device,party2_name,extra_json,"
            "quality_flags) VALUES (" + ",".join("?" * 27) + ")",
            (raw_id, source_id, group_id, leg.pbx_call_id, leg.continuation,
             leg.start_original, leg.start_utc, leg.record_time_original,
             leg.record_utc, leg.time_quality, leg.connected_s, leg.ring_s,
             leg.hold_s, leg.park_s, leg.caller, leg.called, leg.dialed,
             leg.direction_raw, leg.is_internal, leg.direction, leg.status,
             leg.party1_device, leg.party1_name, leg.party2_device,
             leg.party2_name, json.dumps(leg.extra, ensure_ascii=False),
             json.dumps(leg.quality_flags)))
        leg_id = cur.lastrowid
        self.conn.executemany(
            "INSERT OR IGNORE INTO leg_numbers VALUES (?,?,?,?,?)",
            [(leg_id, role, orig, norm, is_ext)
             for role, orig, norm, is_ext in leg.numbers])
        return leg_id

    def _correlate(self, source_id: int, leg) -> int | None:
        """Probable grouping only; never used for official counts. Same
        Call ID with a different start day is treated as ambiguous (PBX
        restart / ID reuse) and gets its own group."""
        if not leg.pbx_call_id:
            return None
        rows = self.conn.execute(
            "SELECT id,first_start_utc FROM call_groups WHERE source_id=? "
            "AND pbx_call_id=? ORDER BY id DESC", (source_id, leg.pbx_call_id)
        ).fetchall()
        for gid, first_start in rows:
            if (first_start and leg.start_utc
                    and first_start[:10] == leg.start_utc[:10]):
                self.conn.execute(
                    "UPDATE call_groups SET last_record_utc=?,group_state=? "
                    "WHERE id=?",
                    (leg.record_utc or leg.start_utc,
                     "closed_hint" if leg.continuation == 0 else "open", gid))
                return gid
        confidence = "ambiguous" if rows else "probable"
        cur = self.conn.execute(
            "INSERT INTO call_groups(source_id,pbx_call_id,first_start_utc,"
            "last_record_utc,confidence,group_state) VALUES (?,?,?,?,?,?)",
            (source_id, leg.pbx_call_id, leg.start_utc,
             leg.record_utc or leg.start_utc, confidence,
             "closed_hint" if leg.continuation == 0 else "open"))
        return cur.lastrowid

    # -- query --------------------------------------------------------------
    def _where(self, f: CallFilter) -> tuple[str, list]:
        clauses, params = [], []
        if f.date_from_utc:
            clauses.append("l.start_utc>=?")
            params.append(f.date_from_utc)
        if f.date_to_utc:
            clauses.append("l.start_utc<?")
            params.append(f.date_to_utc)
        if not f.include_unresolved_time:
            clauses.append("l.start_utc IS NOT NULL")
        if f.directions:
            clauses.append("l.direction IN (%s)" % ",".join("?" * len(f.directions)))
            params.extend(f.directions)
        if f.statuses:
            clauses.append("l.status IN (%s)" % ",".join("?" * len(f.statuses)))
            params.extend(f.statuses)
        if f.min_connected_s is not None:
            clauses.append("l.connected_s>=?")
            params.append(f.min_connected_s)
        if f.max_connected_s is not None:
            clauses.append("l.connected_s<=?")
            params.append(f.max_connected_s)
        if f.extension:
            # IN-subquery lets SQLite drive from the leg_numbers index
            # instead of probing it for every leg (measured 670 ms p95
            # at 1M rows with EXISTS; target is 500 ms).
            clauses.append(
                "l.id IN (SELECT leg_id FROM leg_numbers "
                "WHERE is_extension=1 AND normalized=?)")
            params.append(f.extension.strip())
        if f.phone_contains:
            from .parser import normalize_number
            needle = _like_escape(normalize_number(f.phone_contains))
            clauses.append(
                "l.id IN (SELECT leg_id FROM leg_numbers "
                "WHERE normalized LIKE ? ESCAPE '\\')")
            params.append(f"%{needle}%")
        return (" WHERE " + " AND ".join(clauses)) if clauses else "", params

    def query_calls(self, f: CallFilter, page: int = 1,
                    page_size: int = 50) -> dict:
        page_size = max(1, min(page_size, 500))
        page = max(1, page)
        where, params = self._where(f)
        sort = CallFilter.SORTS.get(f.sort, CallFilter.SORTS["start_desc"])
        with self._lock:
            total = self.conn.execute(
                f"SELECT COUNT(*) FROM call_legs l{where}", params).fetchone()[0]
            # Deferred join: page through ids on the covering index
            # first, then fetch full rows only for the page. A plain
            # OFFSET over full rows measured p95 111 s at page 10000
            # on 1M records.
            rows = self.conn.execute(
                f"SELECT l.*, r.parse_state FROM call_legs l "
                f"JOIN raw_records r ON r.id=l.raw_id "
                f"WHERE l.id IN (SELECT l.id FROM call_legs l{where} "
                f"ORDER BY {sort} LIMIT ? OFFSET ?) "
                f"ORDER BY {sort}",
                params + [page_size, (page - 1) * page_size]).fetchall()
        return {"total": total, "page": page, "page_size": page_size,
                "rows": [dict(r) for r in rows]}

    def summary(self, f: CallFilter) -> dict:
        where, params = self._where(f)
        with self._lock:
            total = self.conn.execute(
                f"SELECT COUNT(*) FROM call_legs l{where}", params).fetchone()[0]
            by_dir = dict(self.conn.execute(
                f"SELECT direction,COUNT(*) FROM call_legs l{where} "
                "GROUP BY direction", params).fetchall())
            by_status = dict(self.conn.execute(
                f"SELECT status,COUNT(*) FROM call_legs l{where} "
                "GROUP BY status", params).fetchall())
        return {"total_records": total, "unit": "smdr_records",
                "incoming": by_dir.get("incoming", 0),
                "outgoing": by_dir.get("outgoing", 0),
                "internal": by_dir.get("internal", 0),
                "unknown_direction": by_dir.get("unknown", 0),
                "connected": by_status.get("connected", 0),
                "not_connected": by_status.get("not_connected", 0),
                "unknown_status": by_status.get("unknown", 0)}

    def call_detail(self, leg_id: int) -> dict | None:
        row = self.conn.execute(
            "SELECT l.*, r.parse_state, r.received_utc, r.sha256, "
            "r.payload AS raw_payload "
            "FROM call_legs l JOIN raw_records r ON r.id=l.raw_id "
            "WHERE l.id=?", (leg_id,)).fetchone()
        if not row:
            return None
        detail = dict(row)
        # Raw SMDR text for the record-details dialog (authenticated
        # local user only; diagnostics stay redacted). Bytes are not
        # JSON/IPC friendly, so decode losslessly-enough for display.
        payload = detail.pop("raw_payload", b"") or b""
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8", errors="replace")
        detail["raw_record"] = str(payload).strip("\r\n")
        detail["numbers"] = [dict(r) for r in self.conn.execute(
            "SELECT role,original,normalized,is_extension FROM leg_numbers "
            "WHERE leg_id=?", (leg_id,))]
        return detail

    def iter_calls(self, f: CallFilter, batch: int = 1000):
        """Stream filtered rows for export without loading all in memory."""
        where, params = self._where(f)
        sort = CallFilter.SORTS.get(f.sort, CallFilter.SORTS["start_desc"])
        offset = 0
        while True:
            with self._lock:
                rows = self.conn.execute(
                    f"SELECT l.*, r.parse_state FROM call_legs l "
                    f"JOIN raw_records r ON r.id=l.raw_id "
                    f"WHERE l.id IN (SELECT l.id FROM call_legs l{where} "
                    f"ORDER BY {sort} LIMIT ? OFFSET ?) "
                    f"ORDER BY {sort}",
                    params + [batch, offset]).fetchall()
            if not rows:
                return
            yield from (dict(r) for r in rows)
            offset += len(rows)

    # -- settings / account / events ---------------------------------------
    def get_setting(self, key: str, default=None):
        row = self.conn.execute(
            "SELECT value_json FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def set_setting(self, key: str, value):
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO settings VALUES (?,?,1,?) ON CONFLICT(key) DO "
                "UPDATE SET value_json=excluded.value_json, "
                "revision=revision+1, updated_utc=excluded.updated_utc",
                (key, json.dumps(value, ensure_ascii=False), utc_now()))

    def log_event(self, severity: str, code: str, details: str = ""):
        with self._lock, self.conn:
            self.conn.execute(
                "INSERT INTO events(event_utc,severity,code,details_redacted) "
                "VALUES (?,?,?,?)", (utc_now(), severity, code, details[:500]))

    def stats(self) -> dict:
        with self._lock:
            q = lambda sql: self.conn.execute(sql).fetchone()[0]
            return {
                "legs": q("SELECT COUNT(*) FROM call_legs"),
                "raw": q("SELECT COUNT(*) FROM raw_records"),
                "quarantined": q("SELECT COUNT(*) FROM raw_records "
                                  "WHERE parse_state='quarantined'"),
                "suspected_repeat": q("SELECT COUNT(*) FROM raw_records "
                                       "WHERE parse_state='suspected_repeat'"),
                "last_received_utc": q("SELECT MAX(received_utc) FROM raw_records"),
                "oldest_record_utc": q(
                    "SELECT MIN(COALESCE(start_utc, received_utc)) "
                    "FROM call_legs JOIN raw_records "
                    "ON raw_records.id=call_legs.raw_id"),
                "newest_record_utc": q(
                    "SELECT MAX(COALESCE(start_utc, received_utc)) "
                    "FROM call_legs JOIN raw_records "
                    "ON raw_records.id=call_legs.raw_id"),
                "db_path": self.path,
                "db_bytes": (os.path.getsize(self.path)
                             if self.path != ":memory:" and os.path.exists(self.path)
                             else 0),
            }

    def integrity_check(self) -> str:
        return self.conn.execute("PRAGMA integrity_check").fetchone()[0]

    def backup_to(self, dest_path: str) -> dict:
        """Consistent online backup + manifest with SHA-256."""
        os.makedirs(os.path.dirname(os.path.abspath(dest_path)), exist_ok=True)
        with self._lock:
            dest = sqlite3.connect(dest_path)
            try:
                self.conn.backup(dest)
            finally:
                dest.close()
        digest = hashlib.sha256(open(dest_path, "rb").read()).hexdigest()
        manifest = {"app": "Raneen SMDR", "schema_version": SCHEMA_VERSION,
                    "created_utc": utc_now(), "sha256": digest,
                    "includes_account": True, "includes_settings": True}
        with open(dest_path + ".manifest.json", "w", encoding="utf-8") as fh:
            json.dump(manifest, fh, ensure_ascii=False, indent=2)
        return manifest

    def apply_retention(self, keep_days: int) -> int:
        """Optional retention: delete legs/raw older than keep_days by
        received time. Never called automatically by default."""
        if keep_days <= 0:
            return 0
        with self._lock, self.conn:
            self.conn.execute(
                "DELETE FROM call_legs WHERE raw_id IN (SELECT id FROM "
                "raw_records WHERE received_utc < datetime('now', ?))",
                (f"-{int(keep_days)} days",))
            cur = self.conn.execute(
                "DELETE FROM raw_records WHERE received_utc < "
                "datetime('now', ?)", (f"-{int(keep_days)} days",))
            return cur.rowcount
