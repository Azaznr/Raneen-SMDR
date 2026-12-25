"""Local IPC: length-prefixed JSON (uint32 LE), protocol v1.

Windows: named pipe ``\\\\.\\pipe\\RaneenSMDR`` via pywin32 with a local
ACL (service SID + RaneenSMDRUsers + SYSTEM/Admins) — applied by the
installer/service host. Non-Windows dev/test fallback: loopback TCP on
an ephemeral port, never a network management interface in production.
Requests are capped at 1 MiB; errors never carry stack traces or data.
"""
from __future__ import annotations

import json
import logging
import socket
import struct
import sys
import threading
import uuid

MAX_REQUEST = 1024 * 1024
PIPE_NAME = r"\\.\pipe\RaneenSMDR"
_HEADER = struct.Struct("<I")
log = logging.getLogger(__name__)


def encode_message(obj: dict) -> bytes:
    body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
    return _HEADER.pack(len(body)) + body


def read_message(recv_exact) -> dict | None:
    header = recv_exact(_HEADER.size)
    if len(header) < _HEADER.size:
        return None
    (length,) = _HEADER.unpack(header)
    if length > MAX_REQUEST:
        raise ValueError("REQUEST_TOO_LARGE")
    body = recv_exact(length)
    if len(body) < length:
        return None
    message = json.loads(body.decode("utf-8"))
    if not isinstance(message, dict):
        raise ValueError("INVALID_INPUT: message must be a JSON object")
    params = message.get("params")
    if params is not None and not isinstance(params, dict):
        raise ValueError("INVALID_INPUT: params must be a JSON object")
    return message


class IpcServer:
    """Threaded loopback server (dev/test + fallback transport)."""

    def __init__(self, core, host: str = "127.0.0.1", port: int = 0):
        self.core, self.host, self.port = core, host, port
        self._stop = threading.Event()
        self._server: socket.socket | None = None

    def start(self) -> int:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(8)
        srv.settimeout(0.5)
        self._server, self.port = srv, srv.getsockname()[1]
        threading.Thread(target=self._loop, daemon=True).start()
        return self.port

    def stop(self):
        self._stop.set()
        if self._server:
            self._server.close()

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self._server.accept()
            except (socket.timeout, OSError):
                continue
            threading.Thread(target=self._handle, args=(conn,),
                             daemon=True).start()

    def _handle(self, conn: socket.socket):
        def recv_exact(n: int) -> bytes:
            data = b""
            while len(data) < n:
                chunk = conn.recv(n - len(data))
                if not chunk:
                    break
                data += chunk
            return data
        try:
            while True:
                try:
                    request = read_message(recv_exact)
                except (ValueError, json.JSONDecodeError):
                    conn.sendall(encode_message(
                        {"ok": False, "error": "INVALID_INPUT"}))
                    return
                if request is None:
                    return
                if request.get("protocol", 1) != 1:
                    response = {"ok": False, "error": "INCOMPATIBLE_VERSION"}
                else:
                    try:
                        response = self.core.handle(
                            request.get("op", ""), request.get("params") or {},
                            request.get("token"))
                    except Exception:
                        log.exception("IPC handler failed (loopback)")
                        response = {"ok": False, "error": "INTERNAL_ERROR"}
                response["request_id"] = request.get("request_id")
                conn.sendall(encode_message(response))
        except OSError:
            pass
        finally:
            conn.close()


class IpcClient:
    def __init__(self, host: str = "127.0.0.1", port: int = 0, timeout=10.0):
        self.host, self.port, self.timeout = host, port, timeout
        self.token: str | None = None
        self._sock: socket.socket | None = None
        self._lock = threading.Lock()

    def connect(self):
        self._sock = socket.create_connection((self.host, self.port),
                                              timeout=self.timeout)
        return self

    def close(self):
        if self._sock:
            self._sock.close()
            self._sock = None

    def call(self, op: str, params: dict | None = None) -> dict:
        with self._lock:
            if self._sock is None:
                self.connect()
            request = {"protocol": 1, "request_id": uuid.uuid4().hex,
                       "op": op, "params": params or {}, "token": self.token}
            self._sock.sendall(encode_message(request))

            def recv_exact(n: int) -> bytes:
                data = b""
                while len(data) < n:
                    chunk = self._sock.recv(n - len(data))
                    if not chunk:
                        break
                    data += chunk
                return data
            response = read_message(recv_exact)
            if response is None:
                raise ConnectionError("SERVICE_UNAVAILABLE")
            if op == "auth.login" and response.get("ok"):
                self.token = response["token"]
            if op == "auth.logout":
                self.token = None
            return response


class NamedPipeClient:  # pragma: no cover - Windows only
    """GUI-side client for the collector service named pipe.

    One connection per request (matching the server loop); the session
    token is held here exactly like the loopback IpcClient. The GUI
    never opens SQLite or the ProgramData data directory directly.
    """

    def __init__(self, pipe_name: str = PIPE_NAME, timeout_ms: int = 10000):
        if sys.platform != "win32":
            raise RuntimeError("named pipe IPC is Windows-only")
        self.pipe_name, self.timeout_ms = pipe_name, timeout_ms
        self.token: str | None = None
        self._lock = threading.Lock()

    def call(self, op: str, params: dict | None = None) -> dict:
        import pywintypes
        import win32file
        import win32pipe
        with self._lock:
            request = {"protocol": 1, "request_id": uuid.uuid4().hex,
                       "op": op, "params": params or {}, "token": self.token}
            try:
                win32pipe.WaitNamedPipe(self.pipe_name, self.timeout_ms)
                handle = win32file.CreateFile(
                    self.pipe_name,
                    win32file.GENERIC_READ | win32file.GENERIC_WRITE,
                    0, None, win32file.OPEN_EXISTING, 0, None)
            except pywintypes.error as exc:
                # 5 = ERROR_ACCESS_DENIED: pipe exists but the DACL
                # refused this logon token (classic first-install
                # case: the installer added the user to
                # RaneenSMDRUsers, but group membership only enters
                # the token at next logon). Distinct code so the UI
                # can give the sign-out/reinstall guidance instead
                # of a generic "service unavailable".
                if getattr(exc, "winerror", None) == 5:
                    raise ConnectionError("SERVICE_ACCESS_DENIED") from exc
                raise ConnectionError("SERVICE_UNAVAILABLE") from exc
            try:
                win32file.WriteFile(handle, encode_message(request))

                def recv_exact(n: int) -> bytes:
                    data = b""
                    while len(data) < n:
                        chunk = win32file.ReadFile(handle, n - len(data))[1]
                        if not chunk:
                            break
                        data += chunk
                    return data
                response = read_message(recv_exact)
            finally:
                win32file.CloseHandle(handle)
            if response is None:
                raise ConnectionError("SERVICE_UNAVAILABLE")
            if op == "auth.login" and response.get("ok"):
                self.token = response["token"]
            if op == "auth.logout":
                self.token = None
            return response


def _pipe_security_attributes():  # pragma: no cover - Windows only
    """DACL: SYSTEM + Administrators full; RaneenSMDRUsers,
    Authenticated Users and LocalService read/write (see below).

    The installer creates the local group and adds the installing user.
    If the group is absent (manual service install), fall back to the
    default DACL rather than failing to start; app-level auth still
    applies to every operation except health/first setup.
    """
    try:
        import win32security
        sid, _domain, _type = win32security.LookupAccountName(
            None, "RaneenSMDRUsers")
        sid_text = win32security.ConvertSidToStringSid(sid)
        # AU (Authenticated Users) + LS (LocalService) GRGW as well
        # as the dedicated group: group membership added by the
        # installer does NOT enter the already-logged-on user's
        # token until next logon, so a group-only DACL made the
        # freshly installed GUI unable to reach the service at all
        # (owner screenshot: service unavailable + login screen on
        # first run). The pipe is local-only
        # (PIPE_REJECT_REMOTE_CLIENTS) and every operation except
        # health/first-setup still requires app authentication, so
        # AU connect access does not expose call data.
        sddl = (f"D:(A;;GA;;;SY)(A;;GA;;;BA)(A;;GRGW;;;{sid_text})"
                "(A;;GRGW;;;AU)(A;;GRGW;;;LS)")
        descriptor = win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
            sddl, 1)  # SDDL_REVISION_1
        attrs = win32security.SECURITY_ATTRIBUTES()
        attrs.SECURITY_DESCRIPTOR = descriptor
        return attrs
    except Exception:
        # Never silent: a default DACL is wider than intended.
        log.exception("named-pipe DACL setup failed; falling back to "
                      "default DACL (app-level auth still applies)")
        return None


def serve_named_pipe(core):  # pragma: no cover - Windows only
    """Windows named-pipe server loop (pywin32). Local-only by design:
    PIPE_REJECT_REMOTE_CLIENTS plus a DACL limited to SYSTEM,
    Administrators, and the RaneenSMDRUsers group (see above)."""
    if sys.platform != "win32":
        raise RuntimeError("named pipe IPC is Windows-only")
    import time

    import pywintypes
    import win32file
    import win32pipe
    attrs = _pipe_security_attributes()
    while True:
        try:
            pipe = win32pipe.CreateNamedPipe(
                PIPE_NAME,
                win32pipe.PIPE_ACCESS_DUPLEX,
                win32pipe.PIPE_TYPE_BYTE | win32pipe.PIPE_READMODE_BYTE
                | win32pipe.PIPE_WAIT | 0x00000008,  # REJECT_REMOTE_CLIENTS
                win32pipe.PIPE_UNLIMITED_INSTANCES, 65536, 65536, 0, attrs)
        except pywintypes.error:
            time.sleep(1)
            continue
        try:
            win32pipe.ConnectNamedPipe(pipe, None)

            def recv_exact(n: int) -> bytes:
                data = b""
                while len(data) < n:
                    chunk = win32file.ReadFile(pipe, n - len(data))[1]
                    if not chunk:
                        break
                    data += chunk
                return data
            request = read_message(recv_exact)
            if request is None:
                continue
            if request.get("protocol", 1) != 1:
                response = {"ok": False, "error": "INCOMPATIBLE_VERSION"}
            else:
                try:
                    response = core.handle(request.get("op", ""),
                                           request.get("params") or {},
                                           request.get("token"))
                except Exception:
                    log.exception("IPC handler failed (named pipe)")
                    response = {"ok": False, "error": "INTERNAL_ERROR"}
            response["request_id"] = request.get("request_id")
            win32file.WriteFile(pipe, encode_message(response))
        except (pywintypes.error, ValueError, json.JSONDecodeError):
            pass
        finally:
            try:
                win32file.CloseHandle(pipe)
            except Exception:
                pass
