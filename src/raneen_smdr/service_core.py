"""Collector service core: owns DB, spool, collector, auth, config.

The GUI never touches SQLite directly; it talks to this core through
local IPC (named pipe on Windows). Config apply is validate-then-swap
with rollback to the previous collector on bind failure.
"""
from __future__ import annotations

import ipaddress
import os
import threading

from . import VERSION
from .auth import AuthService
from .collector import Collector, test_bind
from .db import CallFilter, Database, utc_now
from .pipeline import Pipeline
from .spool import Spool

DEFAULT_CONFIG = {
    "mode": "receive", "pbx_ip": "", "bind_ip": "0.0.0.0", "port": 9000,
    "pbx_timezone": "Asia/Riyadh", "company_name": "", "language": "ar",
    "display_timezone": "Asia/Riyadh", "appearance": "system",
    "retention_days": 0, "idle_lock_minutes": 15, "configured": False,
}


def validate_config(cfg: dict) -> str | None:
    if cfg.get("mode") not in ("receive", "connect"):
        return "INVALID_MODE"
    port = cfg.get("port")
    if not isinstance(port, int) or not (1 <= port <= 65535):
        return "INVALID_PORT"
    pbx_ip = (cfg.get("pbx_ip") or "").strip()
    if pbx_ip:
        try:
            addr = ipaddress.ip_address(pbx_ip)
        except ValueError:
            return "INVALID_PBX_IP"
        if addr.is_unspecified:
            return "INVALID_PBX_IP"
    bind_ip = (cfg.get("bind_ip") or "0.0.0.0").strip()
    try:
        ipaddress.ip_address(bind_ip)
    except ValueError:
        return "INVALID_BIND_IP"
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
    for key in ("pbx_timezone", "display_timezone"):
        try:
            ZoneInfo(cfg.get(key) or "Asia/Riyadh")
        except (ZoneInfoNotFoundError, ValueError):
            return "INVALID_TIMEZONE"
    return None


class ServiceCore:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.db = Database(os.path.join(data_dir, "smdr.sqlite3"))
        self.spool = Spool(os.path.join(data_dir, "spool"))
        self.auth = AuthService(self.db)
        self.config = {**DEFAULT_CONFIG,
                       **(self.db.get_setting("config", {}) or {})}
        self.collector: Collector | None = None
        self.pipeline: Pipeline | None = None
        self._lock = threading.RLock()

    # -- lifecycle ----------------------------------------------------------
    def start(self):
        if self.config.get("configured") and self.config.get("pbx_ip"):
            self._start_collector(self.config)

    def stop(self):
        with self._lock:
            if self.collector:
                self.collector.stop()
                self.collector = None
            self.db.close()

    def _start_collector(self, cfg: dict) -> str | None:
        source_id = self.db.ensure_source(
            cfg["pbx_ip"], cfg["mode"], cfg["port"], cfg.get("bind_ip"),
            cfg.get("pbx_timezone", "Asia/Riyadh"))
        self.pipeline = Pipeline(self.db, self.spool, source_id,
                                 cfg.get("pbx_timezone", "Asia/Riyadh"))
        self.pipeline.session_id = self.db.start_session(source_id, cfg["pbx_ip"])
        self.pipeline.replay_pending()
        collector = Collector(cfg["mode"], cfg["pbx_ip"], cfg["port"],
                              cfg.get("bind_ip") or "0.0.0.0",
                              on_frame=self.pipeline.on_frame)
        collector.start()
        # Give the bind a moment to fail fast for rollback semantics.
        import time
        for _ in range(20):
            if collector.stats.state in ("listening", "connected",
                                         "reconnecting", "degraded"):
                break
            time.sleep(0.05)
        if cfg["mode"] == "receive" and collector.stats.state == "degraded":
            collector.stop(timeout=2)
            return collector.stats.last_error or "BIND_FAILED"
        self.collector = collector
        return None

    # -- IPC operations -----------------------------------------------------
    def handle(self, op: str, params: dict, token: str | None) -> dict:
        params = params or {}
        if op == "health.get":
            return {"ok": True, "version": VERSION, "protocol": 1,
                    "configured": bool(self.config.get("configured")),
                    "state": self.collector.stats.state if self.collector
                    else "unconfigured"}
        if op == "setup.initialize":
            if self.auth.account_exists():
                return {"ok": False, "error": "ALREADY_CONFIGURED"}
            error = self.auth.create_account(params.get("username", ""),
                                             params.get("password", ""))
            if error:
                return {"ok": False, "error": error}
            cfg = {**self.config, **(params.get("config") or {})}
            return self._apply_config(cfg, mark_configured=True)
        if op == "auth.login":
            new_token, error = self.auth.login(params.get("username", ""),
                                               params.get("password", ""))
            if error:
                return {"ok": False, "error": error}
            return {"ok": True, "token": new_token}
        if not self.auth.validate_session(token):
            return {"ok": False, "error": "AUTH_REQUIRED"}
        handler = {
            "auth.logout": lambda: (self.auth.logout(token), {"ok": True})[1],
            "auth.change_password": lambda: self._wrap_error(
                self.auth.change_password(token, params.get("current", ""),
                                          params.get("new", ""))),
            "calls.query": lambda: {"ok": True, **self.db.query_calls(
                self._filter(params), params.get("page", 1),
                params.get("page_size", 50))},
            "calls.summary": lambda: {"ok": True,
                                      **self.db.summary(self._filter(params))},
            "calls.detail": lambda: {"ok": True, "detail":
                                     self.db.call_detail(params.get("leg_id", 0))},
            "config.get": lambda: {"ok": True, "config": self.config},
            "config.validate": lambda: self._wrap_error(
                validate_config({**self.config, **params})),
            "config.apply": lambda: self._apply_config(
                {**self.config, **params}, mark_configured=True),
            "collector.status": lambda: {"ok": True, **self._status()},
            "collector.test": lambda: self._test_connection(params),
            "data.stats": lambda: {"ok": True, **self.db.stats(),
                                   **(self.pipeline.disk_status(self.db.path)
                                      if self.pipeline else {})},
            "diagnostics.get": lambda: {"ok": True, **self._diagnostics()},
        }.get(op)
        if handler is None:
            return {"ok": False, "error": "UNKNOWN_OPERATION"}
        return handler()

    @staticmethod
    def _wrap_error(error: str | None) -> dict:
        return {"ok": error is None, **({"error": error} if error else {})}

    @staticmethod
    def _filter(params: dict) -> CallFilter:
        f = params.get("filter") or {}
        return CallFilter(
            extension=f.get("extension", ""),
            phone_contains=f.get("phone_contains", ""),
            date_from_utc=f.get("date_from_utc"),
            date_to_utc=f.get("date_to_utc"),
            directions=tuple(f.get("directions") or ()),
            statuses=tuple(f.get("statuses") or ()),
            min_connected_s=f.get("min_connected_s"),
            max_connected_s=f.get("max_connected_s"),
            include_unresolved_time=f.get("include_unresolved_time", True),
            sort=f.get("sort", "start_desc"))

    def _apply_config(self, cfg: dict, mark_configured: bool) -> dict:
        error = validate_config(cfg)
        if error:
            return {"ok": False, "error": error}
        with self._lock:
            previous, previous_collector = self.config, self.collector
            if previous_collector:
                previous_collector.stop(timeout=5)
                self.collector = None
            cfg = {**cfg, "configured": mark_configured or cfg.get("configured")}
            start_error = None
            if cfg.get("pbx_ip"):
                start_error = self._start_collector(cfg)
            if start_error:
                # Rollback: restore previous config and collector.
                self.config = previous
                if previous.get("configured") and previous.get("pbx_ip"):
                    self._start_collector(previous)
                self.db.log_event("error", "CONFIG_APPLY_ROLLBACK", start_error)
                return {"ok": False, "error": start_error}
            self.config = cfg
            self.db.set_setting("config", cfg)
            self.auth.idle_seconds = max(
                5, min(cfg.get("idle_lock_minutes", 15), 60)) * 60
            self.db.log_event("info", "CONFIG_APPLIED")
            return {"ok": True, "config": cfg}

    def _test_connection(self, params: dict) -> dict:
        cfg = {**self.config, **params}
        error = validate_config(cfg)
        if error:
            return {"ok": False, "error": error}
        if cfg["mode"] == "receive":
            if self.collector and self.collector.mode == "receive" \
                    and self.collector.port == cfg["port"]:
                return {"ok": True, "detail": "already_listening",
                        "note": "listening is not proof of PBX delivery"}
            ok, detail = test_bind(cfg.get("bind_ip") or "0.0.0.0", cfg["port"])
            return {"ok": ok, "detail": detail,
                    "note": "port free is not proof of PBX delivery"}
        import socket
        try:
            with socket.create_connection((cfg["pbx_ip"], cfg["port"]),
                                          timeout=5):
                return {"ok": True, "detail": "tcp_connected"}
        except OSError as exc:
            return {"ok": False, "error": f"CONNECT_FAILED: {exc.errno or exc}"}

    def _status(self) -> dict:
        stats = self.collector.stats if self.collector else None
        db_stats = self.db.stats()
        return {
            "state": stats.state if stats else "unconfigured",
            "mode": self.config.get("mode"), "port": self.config.get("port"),
            "pbx_ip": self.config.get("pbx_ip"),
            "frames_received": stats.frames_received if stats else 0,
            "accepted": stats.accepted if stats else 0,
            "quarantined": stats.quarantined if stats else 0,
            "rejected_source": stats.rejected_source if stats else 0,
            "last_received_utc": db_stats["last_received_utc"],
            "last_error": stats.last_error if stats else None,
            "spool_bytes": self.spool.size(),
            "db": db_stats,
        }

    def _diagnostics(self) -> dict:
        """Redacted diagnostics: no numbers, names, or raw payloads."""
        return {"version": VERSION, "status": self._status(),
                "integrity": self.db.integrity_check(),
                "generated_utc": utc_now()}
