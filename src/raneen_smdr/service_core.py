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
from .firewall import (collector_program_path, ensure_firewall,
                       network_profiles)
from .db import CallFilter, Database
from .timeutil import is_valid_timezone, system_timezone, utc_now
from .pipeline import Pipeline
from .spool import Spool

def _default_config() -> dict:
    tz = system_timezone()  # from the OS, never hardcoded free text
    return {
        "mode": "receive", "pbx_ip": "", "bind_ip": "0.0.0.0",
        "port": 9000, "pbx_timezone": tz, "company_name": "",
        "language": "ar", "display_timezone": tz,
        "appearance": "system", "retention_days": 0,
        "idle_lock_minutes": 15, "configured": False,
        "company_logo_b64": "", "datetime_format": "yyyy-MM-dd HH:mm:ss",
        "default_page_size": 50, "auto_refresh": True,
        "auto_refresh_seconds": 5, "backup_schedule": "off",
        "last_backup": None,
    }


RETENTION_CHOICES = (0, 30, 90, 180, 365)
DATETIME_FORMATS = ("yyyy-MM-dd HH:mm:ss", "yyyy-MM-dd hh:mm AP",
                    "dd/MM/yyyy HH:mm", "dd/MM/yyyy hh:mm AP",
                    "MM/dd/yyyy hh:mm AP")
PAGE_SIZES = (25, 50, 100)
REFRESH_SECONDS = (5, 10, 30, 60, 300)
BACKUP_SCHEDULES = ("off", "daily", "weekly")
MAX_LOGO_BYTES = 512 * 1024


DEFAULT_CONFIG = _default_config()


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
    for key in ("pbx_timezone", "display_timezone"):
        value = cfg.get(key)
        if value is not None and not is_valid_timezone(str(value)):
            return "INVALID_TIMEZONE"
    if cfg.get("mode") == "connect" and not pbx_ip:
        return "PBX_IP_REQUIRED"
    if cfg.get("retention_days", 0) not in RETENTION_CHOICES:
        return "INVALID_RETENTION"
    if cfg.get("datetime_format", DATETIME_FORMATS[0]) \
            not in DATETIME_FORMATS:
        return "INVALID_DATETIME_FORMAT"
    if cfg.get("default_page_size", 50) not in PAGE_SIZES:
        return "INVALID_PAGE_SIZE"
    if cfg.get("auto_refresh_seconds", 5) not in REFRESH_SECONDS:
        return "INVALID_REFRESH_INTERVAL"
    if cfg.get("backup_schedule", "off") not in BACKUP_SCHEDULES:
        return "INVALID_BACKUP_SCHEDULE"
    if cfg.get("language", "ar") not in ("ar", "en"):
        return "INVALID_LANGUAGE"
    if cfg.get("appearance", "system") not in ("system", "light", "dark"):
        return "INVALID_APPEARANCE"
    logo = cfg.get("company_logo_b64") or ""
    if logo:
        import base64
        try:
            raw = base64.b64decode(logo, validate=True)
        except Exception:
            return "INVALID_LOGO"
        if len(raw) > MAX_LOGO_BYTES or not (
                raw.startswith(b"\x89PNG\r\n\x1a\n")
                or raw.startswith(b"\xff\xd8\xff")):
            return "INVALID_LOGO"
    return None


def local_ip_addresses() -> list[str]:
    """Discover this machine's IPv4 addresses for the bind dropdown
    (no traffic leaves the LAN; the UDP 'connect' only asks the OS
    which source address it would use)."""
    import socket
    found: list[str] = []
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None,
                                       socket.AF_INET):
            ip = info[4][0]
            if ip not in found and not ip.startswith("169.254."):
                found.append(ip)
    except OSError:
        pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("192.0.2.1", 9))  # TEST-NET, sends nothing
            ip = sock.getsockname()[0]
            if ip not in found:
                found.insert(0, ip)
    except OSError:
        pass
    if "127.0.0.1" not in found:
        found.append("127.0.0.1")
    return found


class ServiceCore:
    def __init__(self, data_dir: str):
        self.data_dir = data_dir
        # backups/ (service writes, GUI group reads) and staging/ (GUI
        # group writes a restore candidate, service validates it) are
        # the only data subdirectories the installer ACLs for the GUI
        # group; the DB and spool stay service/admin-only.
        self.backups_dir = os.path.join(data_dir, "backups")
        self.staging_dir = os.path.join(data_dir, "staging")
        for path in (data_dir, self.backups_dir, self.staging_dir):
            os.makedirs(path, exist_ok=True)
        self.db = Database(os.path.join(data_dir, "smdr.sqlite3"))
        self.spool = Spool(os.path.join(data_dir, "spool"))
        self.auth = AuthService(self.db)
        stored = self.db.get_setting("config", {}) or {}
        self.config = {**_default_config(), **stored}
        if not stored.get("auto_refresh_default_applied"):
            # One-time migration (owner: "why must I press refresh?"):
            # installs created while auto-refresh defaulted OFF get
            # it ON every 5 s once; an explicit later choice in
            # Settings is then preserved by the flag.
            self.config.update(auto_refresh=True,
                               auto_refresh_seconds=5,
                               auto_refresh_default_applied=True)
            if stored:
                self.db.set_setting("config", self.config)
        self.collector: Collector | None = None
        self.pipeline: Pipeline | None = None
        self._lock = threading.RLock()

    # -- lifecycle ----------------------------------------------------------
    def start(self):
        if self.config.get("configured") and self.config.get("pbx_ip"):
            self._start_collector(self.config)
        self._backup_stop = threading.Event()

        def _schedule_loop():
            while not self._backup_stop.wait(3600):
                try:
                    self.maybe_scheduled_backup()
                except Exception:
                    self.db.log_event("error", "SCHEDULED_BACKUP_FAILED")

        threading.Thread(target=_schedule_loop, daemon=True,
                         name="backup-schedule").start()
        try:
            self.maybe_scheduled_backup()
        except Exception:
            self.db.log_event("error", "SCHEDULED_BACKUP_FAILED")

    def stop(self):
        stop_event = getattr(self, "_backup_stop", None)
        if stop_event:
            stop_event.set()
        with self._lock:
            if self.collector:
                self.collector.stop()
                self.collector = None
            if self.pipeline:
                self.pipeline.close()
            self.db.close()

    def _start_collector(self, cfg: dict) -> str | None:
        if self.pipeline:  # drain + stop previous worker before replacing
            self.pipeline.close()
            self.pipeline = None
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
            account = self.auth.account_exists()
            return {"ok": True, "version": VERSION, "protocol": 1,
                    # Setup is required until an admin account exists;
                    # "configured" alone must never skip the wizard
                    # (a failed first apply used to strand installs
                    # on a login screen with unknown credentials).
                    "account_exists": account,
                    "setup_required": not account,
                    "configured": bool(account
                                       and self.config.get("configured")),
                    "language": self.config.get("language", "ar"),
                    "appearance": self.config.get("appearance", "system"),
                    "state": self.collector.stats.state if self.collector
                    else "unconfigured"}
        if op == "setup.initialize":
            if self.auth.account_exists():
                return {"ok": False, "error": "ALREADY_CONFIGURED"}
            cfg = {**self.config, **(params.get("config") or {})}
            # Validate BEFORE creating the account, and roll the
            # account back if applying fails: otherwise a bad port/IP
            # strands the install with an account whose password the
            # user may not have finished choosing and no way back
            # into the wizard.
            error = validate_config(cfg)
            if error:
                return {"ok": False, "error": error}
            error = self.auth.create_account(params.get("username", ""),
                                             params.get("password", ""))
            if error:
                return {"ok": False, "error": error}
            result = self._apply_config(cfg, mark_configured=True)
            if not result.get("ok"):
                self.auth.delete_account()
            return result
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
            "auth.me": lambda: {"ok": True,
                                "username": self.auth.username()},
            "auth.change_username": lambda: self._wrap_error(
                self.auth.change_username(
                    token, params.get("current_password", ""),
                    params.get("new_username", ""))),
            "net.local_ips": lambda: {"ok": True,
                                      "ips": local_ip_addresses()},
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
            # retention_days / last_backup are NOT changeable through
            # a general settings save: retention deletes data and has
            # its own confirmed operation (accidental-deletion guard).
            "config.apply": lambda: self._apply_config(
                {**self.config,
                 **{k: v for k, v in params.items()
                    if k not in ("retention_days", "last_backup")}},
                mark_configured=True),
            "collector.status": lambda: {"ok": True, **self._status()},
            "collector.test": lambda: self._test_connection(params),
            "data.stats": lambda: {"ok": True, **self.db.stats(),
                                   "retention_days": self.config.get(
                                       "retention_days", 0),
                                   "backup_schedule": self.config.get(
                                       "backup_schedule", "off"),
                                   "last_backup": self.config.get(
                                       "last_backup"),
                                   "data_dir": self.data_dir,
                                   "backups_dir": self.backups_dir,
                                   "staging_dir": self.staging_dir,
                                   **(self.pipeline.disk_status(self.db.path)
                                      if self.pipeline else {})},
            "data.backup": lambda: self._backup(),
            "data.restore": lambda: self._restore(params),
            "data.verify_backup": lambda: self._verify_backup(params),
            "data.retention_apply": lambda: self._retention_apply(params),
            "data.backup_schedule": lambda: self._backup_schedule(params),
            "diagnostics.get": lambda: {"ok": True, **self._diagnostics()},
        }.get(op)
        if handler is None:
            return {"ok": False, "error": "UNKNOWN_OPERATION"}
        return handler()

    def _backup(self, kind: str = "manual") -> dict:
        """Create a backup inside backups/; the GUI copies it out to the
        user-chosen path (the service account cannot write user folders,
        and the GUI must not open the live DB)."""
        if self.pipeline:
            self.pipeline.flush()  # include every queued frame
        from datetime import datetime, timezone
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        prefix = ("raneen-smdr-auto-backup" if kind == "scheduled"
                  else "raneen-smdr-backup")
        name = f"{prefix}-{stamp}.sqlite3"
        path = os.path.join(self.backups_dir, name)
        manifest = self.db.backup_to(path)
        self.config = {**self.config, "last_backup": {
            "utc": manifest["created_utc"], "filename": name,
            "path": path, "kind": kind}}
        self.db.set_setting("config", self.config)
        self.db.log_event("info", "BACKUP_CREATED", kind)
        return {"ok": True, "filename": name, "path": path,
                "manifest": manifest}

    def _backup_schedule(self, params: dict) -> dict:
        schedule = params.get("schedule")
        if schedule not in BACKUP_SCHEDULES:
            return {"ok": False, "error": "INVALID_BACKUP_SCHEDULE"}
        self.config = {**self.config, "backup_schedule": schedule}
        self.db.set_setting("config", self.config)
        self.db.log_event("info", "BACKUP_SCHEDULE_SET", schedule)
        return {"ok": True, "backup_schedule": schedule}

    def maybe_scheduled_backup(self, now=None) -> bool:
        """Daily/weekly automatic backup, checked by the service
        loop. Keeps the newest 7 auto backups; manual and
        pre-restore backups are never pruned."""
        from datetime import datetime, timedelta, timezone
        schedule = self.config.get("backup_schedule", "off")
        if schedule == "off":
            return False
        now = now or datetime.now(timezone.utc)
        last = (self.config.get("last_backup") or {}).get("utc")
        if last:
            try:
                last_dt = datetime.fromisoformat(
                    last.replace("Z", "+00:00"))
            except ValueError:
                last_dt = None
            interval = timedelta(days=1 if schedule == "daily" else 7)
            if last_dt and now - last_dt < interval:
                return False
        self._backup(kind="scheduled")
        autos = sorted(
            (f for f in os.listdir(self.backups_dir)
             if f.startswith("raneen-smdr-auto-backup-")
             and f.endswith(".sqlite3")),
            reverse=True)
        for stale in autos[7:]:
            for suffix in ("", ".manifest.json"):
                try:
                    os.remove(os.path.join(self.backups_dir,
                                           stale + suffix))
                except OSError:
                    pass
        return True

    def _retention_apply(self, params: dict) -> dict:
        """Separate, confirmed retention save. Enabling deletion
        requires explicit confirmation and takes a backup BEFORE
        any record is deleted; the policy then applies once now
        and is stored. Returning to permanent never deletes."""
        days = params.get("days")
        if days not in RETENTION_CHOICES:
            return {"ok": False, "error": "INVALID_RETENTION"}
        deleted, backup_name = 0, None
        if days > 0:
            if not params.get("confirm"):
                return {"ok": False,
                        "error": "RETENTION_CONFIRM_REQUIRED"}
            backup_name = self._backup(kind="pre-retention")["filename"]
            deleted = self.db.apply_retention(days)
        self.config = {**self.config, "retention_days": days}
        self.db.set_setting("config", self.config)
        self.db.log_event("warning" if days else "info",
                          "RETENTION_SET", f"days={days} deleted={deleted}")
        return {"ok": True, "retention_days": days,
                "deleted": deleted, "backup_filename": backup_name}

    def _verify_backup(self, params: dict) -> dict:
        name = os.path.basename(params.get("filename") or "")
        if not name or name != (params.get("filename") or ""):
            return {"ok": False, "error": "INVALID_FILENAME"}
        path = os.path.join(self.staging_dir, name)
        if not os.path.isfile(path):
            return {"ok": False, "error": "FILE_NOT_FOUND"}
        from .backup import backup_details
        return backup_details(path)

    def _restore(self, params: dict) -> dict:
        """Restore a candidate the GUI staged in staging/ (basename only,
        no path traversal). Validation/rollback live in backup.py."""
        name = os.path.basename(params.get("filename") or "")
        if not name or name != (params.get("filename") or ""):
            return {"ok": False, "error": "INVALID_FILENAME"}
        path = os.path.join(self.staging_dir, name)
        if not os.path.isfile(path):
            return {"ok": False, "error": "FILE_NOT_FOUND"}
        from .backup import restore_database
        self.last_pre_restore_backup = None
        with self._lock:
            ok, message = restore_database(
                self, path, pre_restore_dir=self.backups_dir)
        try:
            os.remove(path)
            manifest = path + ".manifest.json"
            if os.path.exists(manifest):
                os.remove(manifest)
        except OSError:
            pass
        return {"ok": ok,
                "pre_restore_backup": getattr(
                    self, "last_pre_restore_backup", None),
                **({} if ok else {"error": message})}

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
            if cfg.get("mode") == "receive":
                # Port change: refresh the port rule. The service
                # account usually cannot; the program-scoped rule
                # from the installer already covers any port, and
                # the GUI offers one-click elevated repair.
                self._firewall_status = ensure_firewall(
                    cfg.get("port", 9000), collector_program_path())
            self.auth.idle_seconds = max(
                5, min(cfg.get("idle_lock_minutes", 15), 60)) * 60
            self.db.log_event("info", "CONFIG_APPLIED")
            return {"ok": True, "config": cfg}

    def _test_connection(self, params: dict) -> dict:
        cfg = {**self.config, **params}
        error = validate_config(cfg)
        if error:
            return {"ok": False, "error": error}
        # Testing never stops or reconfigures the running collector:
        # receive only probes bindability, connect reuses the live
        # session fact instead of opening a second PBX connection.
        if cfg["mode"] == "receive":
            bind_ip = cfg.get("bind_ip") or "0.0.0.0"
            if self.collector and self.collector.mode == "receive" \
                    and self.collector.port == cfg["port"] \
                    and self.collector.bind_ip == bind_ip:
                return {"ok": True, "detail": "already_listening",
                        "note": "listening is not proof of PBX delivery"}
            ok, detail = test_bind(bind_ip, cfg["port"])
            if ok:
                return {"ok": True, "detail": "port_free",
                        "note": "port free is not proof of PBX delivery"}
            # detail is already a stable code from classify_bind_error
            # (Windows WSAEACCES on a taken non-privileged port maps
            # to PORT_IN_USE there, not PORT_PERMISSION_DENIED).
            return {"ok": False, "error": detail}
        if not cfg.get("pbx_ip"):
            return {"ok": False, "error": "PBX_IP_REQUIRED"}
        if self.collector and self.collector.mode == "connect" \
                and self.collector.pbx_ip == cfg["pbx_ip"] \
                and self.collector.port == cfg["port"] \
                and self.collector.stats.state == "connected":
            return {"ok": True, "detail": "already_connected"}
        import errno as errno_mod
        import socket
        try:
            with socket.create_connection((cfg["pbx_ip"], cfg["port"]),
                                          timeout=5):
                return {"ok": True, "detail": "tcp_connected"}
        except socket.timeout:
            return {"ok": False, "error": "CONNECT_TIMEOUT"}
        except ConnectionRefusedError:
            return {"ok": False, "error": "CONNECT_REFUSED"}
        except OSError as exc:
            if exc.errno in (errno_mod.EHOSTUNREACH,
                             errno_mod.ENETUNREACH, 10065, 10051):
                return {"ok": False, "error": "CONNECT_UNREACHABLE"}
            return {"ok": False, "error": "CONNECT_FAILED"}

    def _status(self) -> dict:
        stats = self.collector.stats if self.collector else None
        db_stats = self.db.stats()
        return {
            "state": stats.state if stats else "unconfigured",
            "mode": self.config.get("mode"), "port": self.config.get("port"),
            "pbx_ip": self.config.get("pbx_ip"),
            "frames_received": stats.frames_received if stats else 0,
            "accepted": (self.pipeline.counters["accepted"]
                         if self.pipeline else 0),
            "quarantined": (self.pipeline.counters["quarantined"]
                            if self.pipeline else 0),
            "queue_depth": (self.pipeline._queue.qsize()
                            if self.pipeline else 0),
            "rejected_source": stats.rejected_source if stats else 0,
            "last_received_utc": db_stats["last_received_utc"],
            "last_error": stats.last_error if stats else None,
            "spool_bytes": self.spool.size(),
            "db": db_stats,
            # Plain-language diagnosis inputs for the GUI checklist:
            # where Avaya must send, and whether Windows may be
            # silently classifying this LAN as Public.
            "local_ips": local_ip_addresses(),
            "network_profiles": network_profiles(),
            "firewall": getattr(self, "_firewall_status",
                                {"ok": None, "reason": "installer"}),
        }

    def _diagnostics(self) -> dict:
        """Redacted diagnostics: no numbers, names, or raw payloads."""
        return {"version": VERSION, "status": self._status(),
                "integrity": self.db.integrity_check(),
                "generated_utc": utc_now()}
