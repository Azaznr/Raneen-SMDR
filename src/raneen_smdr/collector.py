"""SMDR TCP collector: Receive (PBX pushes) and Connect (app pulls).

Framing: TCP is a byte stream; records are CRLF/LF terminated. Partial
packets and multiple records per packet are handled. Oversized frames
are quarantined (bounded sample) and the connection is closed; the
collector keeps serving subsequent connections. Idle connections are
kept open (IP Office holds SMDR open between calls).
"""
from __future__ import annotations

import ipaddress
import socket
import threading
import time
from dataclasses import dataclass, field
from typing import Callable

from .timeutil import utc_now

# on_frame(payload, peer_ip, force_quarantine) -> outcome state string.
# The callback must durably spool before returning "queued"/"accepted".
OnFrame = Callable[[bytes, str, bool], str]

MAX_FRAME = 64 * 1024
MAX_CONNECTIONS = 4
RECV_CHUNK = 65536
SOCKET_TIMEOUT_S = 1.0
CONNECT_TIMEOUT_S = 10
BACKOFF_MAX_S = 60.0


@dataclass
class CollectorStats:
    bytes_received: int = 0
    frames_received: int = 0
    accepted: int = 0
    quarantined: int = 0
    suspected_repeat: int = 0
    rejected_source: int = 0
    connections: int = 0
    last_received_utc: str | None = None
    last_error: str | None = None
    state: str = "unconfigured"  # listening|connected|reconnecting|degraded|stopped


class Framer:
    """Incremental CRLF/LF framer with a hard size bound."""

    def __init__(self, max_frame: int = MAX_FRAME):
        self.buffer = bytearray()
        self.max_frame = max_frame
        self.oversized = False

    def feed(self, chunk: bytes) -> list[bytes]:
        self.buffer += chunk
        frames = []
        while True:
            idx = self.buffer.find(b"\n")
            if idx < 0:
                if len(self.buffer) > self.max_frame:
                    self.oversized = True
                break
            frame = bytes(self.buffer[:idx]).rstrip(b"\r")
            del self.buffer[:idx + 1]
            if len(frame) > self.max_frame:
                # Newline-terminated but oversized: quarantine a bounded
                # sample, never ingest it as a normal record.
                self.oversized = True
                self.buffer = bytearray(frame[:self.max_frame])
                break
            if frame.strip():
                frames.append(frame)
        return frames

    def leftover(self) -> bytes:
        return bytes(self.buffer)


class Collector:
    """Owns transport only; frames go to
    ``on_frame(payload, peer_ip, force_quarantine)`` which must durably
    spool before returning an outcome state string."""

    def __init__(self, mode: str, pbx_ip: str, port: int,
                 bind_ip: str = "0.0.0.0",
                 on_frame: OnFrame | None = None):
        if mode not in ("receive", "connect"):
            raise ValueError(f"unknown collector mode: {mode!r}")
        self.mode, self.pbx_ip, self.port, self.bind_ip = mode, pbx_ip, port, bind_ip
        self.on_frame = on_frame or (lambda payload, peer, force_q=False: "accepted")
        self.stats = CollectorStats()
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self._server: socket.socket | None = None
        self._sem = threading.BoundedSemaphore(MAX_CONNECTIONS)

    # -- lifecycle ----------------------------------------------------------
    def start(self):
        self._stop.clear()
        target = self._receive_loop if self.mode == "receive" else self._connect_loop
        t = threading.Thread(target=target, daemon=True, name="smdr-collector")
        t.start()
        self._threads.append(t)

    def stop(self, timeout: float = 20.0):
        self._stop.set()
        if self._server:
            try:
                self._server.close()
            except OSError:
                pass
        for t in self._threads:
            t.join(timeout=timeout)
        self.stats.state = "stopped"

    # -- receive ------------------------------------------------------------
    def _receive_loop(self):
        try:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((self.bind_ip, self.port))
            srv.listen(8)
            srv.settimeout(SOCKET_TIMEOUT_S)
            self._server = srv
            self.stats.state = "listening"
            while not self._stop.is_set():
                try:
                    conn, addr = srv.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                if not self._source_allowed(addr[0]):
                    self.stats.rejected_source += 1
                    conn.close()
                    continue
                if not self._sem.acquire(blocking=False):
                    conn.close()
                    continue
                self.stats.connections += 1
                threading.Thread(target=self._handle_conn,
                                 args=(conn, addr[0]), daemon=True).start()
        except OSError as exc:
            self.stats.state = "degraded"
            self.stats.last_error = f"PORT_IN_USE_OR_BIND: {exc.errno or exc}"

    def _source_allowed(self, peer_ip: str) -> bool:
        if not self.pbx_ip:
            return True
        try:
            return ipaddress.ip_address(peer_ip) == ipaddress.ip_address(self.pbx_ip)
        except ValueError:
            return False

    def _handle_conn(self, conn: socket.socket, peer_ip: str):
        framer = Framer()
        try:
            conn.settimeout(SOCKET_TIMEOUT_S)
            while not self._stop.is_set():
                try:
                    chunk = conn.recv(RECV_CHUNK)
                except socket.timeout:
                    continue  # idle is normal between calls
                except OSError:
                    break
                if not chunk:
                    break
                self.stats.bytes_received += len(chunk)
                for frame in framer.feed(chunk):
                    self._deliver(frame, peer_ip)
                if framer.oversized:
                    self._deliver(framer.leftover()[:MAX_FRAME], peer_ip,
                                  force_quarantine=True)
                    break
            leftover = framer.leftover()
            if leftover.strip() and not framer.oversized:
                # Truncated frame at EOF: quarantine, never drop silently.
                self._deliver(leftover, peer_ip, force_quarantine=True)
        finally:
            try:
                conn.close()
            except OSError:
                pass
            self._sem.release()

    # -- connect ------------------------------------------------------------
    def _connect_loop(self):
        delay = 1.0
        while not self._stop.is_set():
            try:
                self.stats.state = "reconnecting"
                with socket.create_connection((self.pbx_ip, self.port),
                                              timeout=CONNECT_TIMEOUT_S) as conn:
                    self.stats.state = "connected"
                    self.stats.connections += 1
                    delay = 1.0
                    framer = Framer()
                    conn.settimeout(SOCKET_TIMEOUT_S)
                    while not self._stop.is_set():
                        try:
                            chunk = conn.recv(RECV_CHUNK)
                        except socket.timeout:
                            continue
                        if not chunk:
                            break
                        self.stats.bytes_received += len(chunk)
                        for frame in framer.feed(chunk):
                            self._deliver(frame, self.pbx_ip)
                        if framer.oversized:
                            self._deliver(framer.leftover()[:MAX_FRAME],
                                          self.pbx_ip, force_quarantine=True)
                            break
            except OSError as exc:
                self.stats.last_error = f"CONNECT_FAILED: {exc.errno or exc}"
            if self._stop.wait(delay):
                break
            delay = min(delay * 2, BACKOFF_MAX_S)  # bounded backoff 1..60s

    def _deliver(self, frame: bytes, peer_ip: str,
                 force_quarantine: bool = False):
        self.stats.frames_received += 1
        try:
            state = self.on_frame(frame, peer_ip, force_quarantine)
        except Exception as exc:  # spool/db failure: degraded, not silent
            self.stats.state = "degraded"
            self.stats.last_error = f"INGEST_FAILED: {type(exc).__name__}"
            return
        if state == "queued":
            pass  # accepted/quarantined counted by the pipeline worker
        elif state == "accepted":
            self.stats.accepted += 1
        elif state == "suspected_repeat":
            self.stats.suspected_repeat += 1
            self.stats.accepted += 1
        else:
            self.stats.quarantined += 1
        self.stats.last_received_utc = utc_now()


def classify_bind_error(errno_value: int | None, port: int) -> str:
    """Map a bind-probe errno to a stable error code.

    Windows reports a taken port as WSAEADDRINUSE (10048), but with
    SO_REUSEADDR it can instead surface WSAEACCES (10013) — the same
    code used for excluded port ranges. 10013 on a non-privileged
    port therefore means "unavailable/in use", not a permissions
    problem the user can fix by running as administrator; only a
    privileged port (<1024) is a genuine permission denial. POSIX
    EACCES (13) keeps its permission meaning.
    """
    if errno_value in (99, 10049):  # EADDRNOTAVAIL / WSAEADDRNOTAVAIL
        return "BIND_IP_NOT_LOCAL"
    if errno_value == 13:  # POSIX EACCES (privileged port)
        return "PORT_PERMISSION_DENIED"
    if errno_value == 10013:  # WSAEACCES
        return ("PORT_PERMISSION_DENIED" if port < 1024
                else "PORT_IN_USE")
    # 98 EADDRINUSE, 10048 WSAEADDRINUSE, and anything else: the
    # port could not be taken over.
    return "PORT_IN_USE"


def test_bind(bind_ip: str, port: int) -> tuple[bool, str]:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.bind((bind_ip, port))
        return True, "ok"
    except OSError as exc:
        return False, classify_bind_error(exc.errno, port)
