"""Windows Firewall handling so a non-technical customer never has
to touch it.

Field lesson (2026-12-27): the installer rule was scoped to
private/domain profiles, so on a server whose network Windows had
classified as Public the collector listened, the service showed
Running, and zero calls arrived — with nothing in the product
explaining why. The rules here therefore cover ALL profiles but
stay narrowly scoped: the collector program itself, and the SMDR
TCP port from the local subnet only. The app additionally drops
any source that is not the configured PBX IP.

The service runs as LocalService and cannot change firewall rules;
the installer (admin consent) creates them, and the GUI's one-click
repair re-creates them through a UAC elevation prompt. A port
change is covered automatically by the program-scoped rule.
"""
from __future__ import annotations

import os
import subprocess
import sys

PROGRAM_RULE = "Raneen SMDR Collector"
PORT_RULE = "Raneen SMDR Port"
DEFAULT_PORTS = (7082, 9000)  # Avaya SMDR standard + product default


def netsh_commands(port: int, program: str | None = None) -> list[list[str]]:
    """Delete-then-add commands (idempotent) for both rules.

    profile=any is deliberate: a Public-classified LAN must not
    silently break call collection. Scope stays tight via the
    program path and, for the port rule, remoteip=localsubnet.
    """
    ports = sorted({int(port), *DEFAULT_PORTS})
    commands = [
        ["netsh.exe", "advfirewall", "firewall", "delete", "rule",
         f"name={PROGRAM_RULE}"],
        ["netsh.exe", "advfirewall", "firewall", "delete", "rule",
         f"name={PORT_RULE}"],
    ]
    if program:
        commands.append(
            ["netsh.exe", "advfirewall", "firewall", "add", "rule",
             f"name={PROGRAM_RULE}", "dir=in", "action=allow",
             f"program={program}", "protocol=TCP",
             "profile=any", "enable=yes"])
    commands.append(
        ["netsh.exe", "advfirewall", "firewall", "add", "rule",
         f"name={PORT_RULE}", "dir=in", "action=allow",
         "protocol=TCP",
         "localport=" + ",".join(str(p) for p in ports),
         "remoteip=localsubnet", "profile=any", "enable=yes"])
    return commands


def ensure_firewall(port: int, program: str | None = None,
                    runner=None) -> dict:
    """Best-effort rule creation. Never raises; reports honestly.

    Succeeds from the installer/elevated GUI; from the LocalService
    collector it will normally be denied, which is recorded so the
    UI can offer the one-click elevated repair instead.
    """
    if sys.platform != "win32" and runner is None:
        return {"ok": False, "reason": "not_windows"}
    run = runner or (lambda cmd: subprocess.run(
        cmd, capture_output=True, timeout=20).returncode)
    try:
        codes = [run(cmd) for cmd in netsh_commands(port, program)]
    except Exception as exc:  # never break collection over firewall
        return {"ok": False, "reason": type(exc).__name__}
    # Delete commands may fail when the rule is absent; the adds
    # (last two / last one) are what must succeed.
    adds = codes[2:] if program else codes[2:]
    if adds and all(code == 0 for code in adds):
        return {"ok": True, "reason": "rules_applied"}
    return {"ok": False, "reason": "access_denied"}


def parse_network_profiles(output: str) -> list[dict]:
    """Parse Get-NetConnectionProfile list output into dicts."""
    profiles, current = [], {}
    for line in (output or "").splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        if key == "Name" and current:
            profiles.append(current)
            current = {}
        if key in ("Name", "InterfaceAlias", "NetworkCategory",
                   "IPv4Connectivity"):
            current[key] = value
    if current:
        profiles.append(current)
    return profiles


def network_profiles(runner=None) -> list[dict]:
    """Detect Windows network categories (Public/Private/Domain)."""
    if sys.platform != "win32" and runner is None:
        return []
    run = runner or (lambda: subprocess.run(
        ["powershell.exe", "-NoProfile", "-Command",
         "Get-NetConnectionProfile | Format-List Name,"
         "InterfaceAlias,NetworkCategory,IPv4Connectivity"],
        capture_output=True, text=True, timeout=20).stdout)
    try:
        return parse_network_profiles(run())
    except Exception:
        return []


def repair_script(port: int, program: str | None = None) -> str:
    """Batch text the elevated helper runs (also shown in tests)."""
    lines = ["@echo off"]
    for cmd in netsh_commands(port, program):
        quoted = []
        for arg in cmd:
            if "=" in arg and (" " in arg.split("=", 1)[1]):
                key, _, value = arg.partition("=")
                quoted.append(f'{key}="{value}"')
            else:
                quoted.append(arg)
        lines.append(" ".join(quoted))
    return "\r\n".join(lines) + "\r\n"


def launch_elevated_repair(port: int,
                           program: str | None = None) -> dict:
    """One-click 'إصلاح الاتصال': write the repair batch to temp
    and run it elevated (single UAC consent). Windows only."""
    if sys.platform != "win32":
        return {"ok": False, "reason": "not_windows"}
    import tempfile
    fd, path = tempfile.mkstemp(prefix="raneen-smdr-firewall-",
                                suffix=".bat")
    with os.fdopen(fd, "w", encoding="ascii", errors="ignore") as fh:
        fh.write(repair_script(port, program))
    try:
        import ctypes
        result = ctypes.windll.shell32.ShellExecuteW(
            None, "runas", path, None, None, 0)  # SW_HIDE
        if int(result) > 32:
            return {"ok": True, "reason": "elevation_requested"}
        return {"ok": False, "reason": "elevation_declined"}
    except Exception as exc:
        return {"ok": False, "reason": type(exc).__name__}


def collector_program_path() -> str | None:
    """Path of the collector exe when frozen/installed, else None."""
    if getattr(sys, "frozen", False):
        exe = os.path.abspath(sys.executable)
        # GUI lives in {app}\ui, collector in {app}\service.
        candidate = os.path.join(os.path.dirname(os.path.dirname(exe)),
                                 "service", "RaneenSMDRCollector.exe")
        if os.path.exists(candidate):
            return candidate
        if "collector" in os.path.basename(exe).lower():
            return exe
    return None
