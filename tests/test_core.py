"""DB, spool, pipeline, collector, auth, IPC, backup, recovery tests."""
import os
import socket
import time
from datetime import datetime

import pytest

from raneen_smdr.collector import Collector, Framer
from raneen_smdr.db import CallFilter, Database
from raneen_smdr.ipc import IpcClient, IpcServer
from raneen_smdr.pipeline import Pipeline
from raneen_smdr.service_core import ServiceCore
from raneen_smdr.simulator import MockPbxServer, make_record, sample_records, send_records
from raneen_smdr.spool import Spool

BASE = datetime(2026, 12, 25, 9, 0, 0)


@pytest.fixture()
def core(tmp_path):
    c = ServiceCore(str(tmp_path / "data"))
    yield c
    try:
        c.stop()
    except Exception:
        pass


def wait_for(predicate, timeout=10.0):
    """Poll until predicate() or timeout; fixed sleeps flake on slow
    Windows CI runners (0.9.1-rc.4 build, 2026-12-25)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()

def configured(core, port=0):
    import socket as s
    if not port:
        with s.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
    response = core.handle("setup.initialize", {
        "username": "admin", "password": "correct horse battery",
        "config": {"mode": "receive", "pbx_ip": "127.0.0.1",
                   "bind_ip": "127.0.0.1", "port": port,
                   "pbx_timezone": "Asia/Riyadh"}}, None)
    assert response["ok"], response
    return port


def test_framer_partial_and_multi():
    framer = Framer()
    record = make_record(BASE)
    assert framer.feed(record[:20]) == []
    frames = framer.feed(record[20:] + record)
    assert len(frames) == 2


def test_ingest_query_summary_dedup(core):
    port = configured(core)
    send_records("127.0.0.1", port, sample_records(9, BASE), fragment=17)
    for _ in range(100):
        if core.db.stats()["legs"] >= 9:
            break
        time.sleep(0.1)
    token = core.handle("auth.login", {"username": "admin",
                                       "password": "correct horse battery"},
                        None)["token"]
    result = core.handle("calls.query", {"filter": {}, "page": 1,
                                         "page_size": 50}, token)
    assert result["total"] == 9
    summary = core.handle("calls.summary", {"filter": {}}, token)
    assert summary["incoming"] == 3 and summary["outgoing"] == 3
    assert summary["internal"] == 3 and summary["unit"] == "smdr_records"
    by_ext = core.handle("calls.query", {
        "filter": {"extension": "202"}}, token)
    assert by_ext["total"] == 3
    by_phone = core.handle("calls.query", {
        "filter": {"phone_contains": "500011"}}, token)
    assert by_phone["total"] == 3
    # Byte-identical repeat: kept, flagged, never silently deleted.
    send_records("127.0.0.1", port, [sample_records(1, BASE)[0]])
    for _ in range(100):
        if core.db.stats()["legs"] >= 10:
            break
        time.sleep(0.1)
    stats = core.db.stats()
    assert stats["legs"] == 10 and stats["suspected_repeat"] == 1


def test_quarantine_and_source_filter(core):
    port = configured(core)
    with socket.create_connection(("127.0.0.1", port)) as conn:
        conn.sendall(b"garbage,record\r\n")
        conn.sendall(b"truncated-without-terminator")
    assert wait_for(lambda: core.db.stats()["quarantined"] >= 2)
    assert core.db.stats()["legs"] == 0


def test_crash_recovery_replay(tmp_path):
    db = Database(str(tmp_path / "db.sqlite3"))
    spool = Spool(str(tmp_path / "spool"))
    source = db.ensure_source("127.0.0.1", "receive", 9000)
    pipeline = Pipeline(db, spool, source)
    record = make_record(BASE).rstrip(b"\r\n")
    # Simulate crash after spool append, before DB commit/checkpoint.
    spool.append(record, "2026-12-25T06:00:00.000000Z")
    assert db.stats()["legs"] == 0
    assert pipeline.replay_pending() == 1
    assert db.stats()["legs"] == 1
    # Replay again: UUID idempotency, no duplicate leg.
    spool.set_checkpoint(0)
    pipeline.replay_pending()
    assert db.stats()["legs"] == 1
    db.close()


def test_auth_lockout_and_sessions(core):
    configured(core)
    for _ in range(5):
        response = core.handle("auth.login", {
            "username": "admin", "password": "wrong password here"}, None)
        assert not response["ok"]
    locked = core.handle("auth.login", {
        "username": "admin", "password": "correct horse battery"}, None)
    assert locked["error"] == "ACCOUNT_LOCKED"
    assert core.handle("calls.query", {}, None)["error"] == "AUTH_REQUIRED"
    assert core.handle("calls.query", {}, "bogus")["error"] == "AUTH_REQUIRED"


def test_password_policy(core):
    response = core.handle("setup.initialize", {
        "username": "admin", "password": "short", "config": {}}, None)
    assert response["error"] == "PASSWORD_TOO_SHORT"


def test_ipc_roundtrip(core):
    configured(core)
    server = IpcServer(core)
    port = server.start()
    try:
        client = IpcClient(port=port).connect()
        assert client.call("health.get")["ok"]
        assert client.call("auth.login", {
            "username": "admin",
            "password": "correct horse battery"})["ok"]
        assert client.call("calls.summary", {"filter": {}})["ok"]
        client.close()
    finally:
        server.stop()


def test_connect_mode(core):
    mock = MockPbxServer(sample_records(6, BASE))
    port = mock.start()
    try:
        response = core.handle("setup.initialize", {
            "username": "admin", "password": "correct horse battery",
            "config": {"mode": "connect", "pbx_ip": "127.0.0.1",
                       "port": port, "pbx_timezone": "Asia/Riyadh"}}, None)
        assert response["ok"], response
        assert wait_for(lambda: core.db.stats()["legs"] == 6)
    finally:
        mock.stop()


def test_backup_restore_rollback(core, tmp_path):
    port = configured(core)
    send_records("127.0.0.1", port, sample_records(3, BASE))
    assert wait_for(lambda: core.db.stats()["legs"] == 3)
    backup = str(tmp_path / "backup.sqlite3")
    manifest = core.db.backup_to(backup)
    assert manifest["sha256"]
    send_records("127.0.0.1", port,
                 sample_records(3, datetime(2026, 12, 26, 9, 0)))
    assert wait_for(lambda: core.db.stats()["legs"] == 6)
    from raneen_smdr.backup import restore_database, validate_backup
    assert validate_backup(backup)[0]
    ok, _ = restore_database(core, backup)
    assert ok and core.db.stats()["legs"] == 3
    bad = tmp_path / "bad.sqlite3"
    bad.write_bytes(b"not a database")
    assert not validate_backup(str(bad))[0]


def test_config_rollback_on_port_conflict(core):
    port = configured(core)
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    taken = blocker.getsockname()[1]
    try:
        token = core.handle("auth.login", {
            "username": "admin", "password": "correct horse battery"},
            None)["token"]
        response = core.handle("config.apply", {
            "mode": "receive", "pbx_ip": "127.0.0.1",
            "bind_ip": "127.0.0.1", "port": taken}, token)
        assert not response["ok"]
        assert core.config["port"] == port  # previous config restored
    finally:
        blocker.close()


def test_no_hub_or_tarmiz_dependency():
    import pathlib
    src = pathlib.Path(__file__).parent.parent / "src"
    for path in src.rglob("*.py"):
        for line in path.read_text(encoding="utf-8").lower().splitlines():
            if line.strip().startswith(("import ", "from ")):
                assert "tarmiz" not in line, path
                assert "callcenter" not in line, path
                assert "raneen_hub" not in line, path


def test_backup_restore_via_ipc_ops(core, tmp_path):
    """Installed-product path: service writes backups/, GUI stages the
    restore candidate in staging/, basename-only (no traversal)."""
    import os
    import shutil
    port = configured(core)
    send_records("127.0.0.1", port, sample_records(3, BASE))
    assert wait_for(lambda: core.db.stats()["legs"] == 3)
    token = core.handle("auth.login", {
        "username": "admin", "password": "correct horse battery"},
        None)["token"]
    result = core.handle("data.backup", {}, token)
    assert result["ok"] and os.path.isfile(result["path"])
    assert os.path.isfile(result["path"] + ".manifest.json")
    send_records("127.0.0.1", port,
                 sample_records(3, datetime(2026, 12, 26, 9, 0)))
    assert wait_for(lambda: core.db.stats()["legs"] == 6)
    stats = core.handle("data.stats", {}, token)
    staged = os.path.join(stats["staging_dir"], "candidate.sqlite3")
    shutil.copyfile(result["path"], staged)
    shutil.copyfile(result["path"] + ".manifest.json",
                    staged + ".manifest.json")
    bad = core.handle("data.restore", {"filename": "../candidate.sqlite3"},
                      token)
    assert not bad["ok"] and bad["error"] == "INVALID_FILENAME"
    restored = core.handle("data.restore",
                           {"filename": "candidate.sqlite3"}, token)
    assert restored["ok"], restored
    assert core.db.stats()["legs"] == 3
    assert not os.path.exists(staged)  # staged candidate cleaned up


def test_pipeline_group_commit_counters(core):
    port = configured(core)
    send_records("127.0.0.1", port, sample_records(9, BASE))
    assert wait_for(lambda: core.pipeline.counters["accepted"] == 9)
    core.pipeline.flush()
    assert core.db.stats()["legs"] == 9
    assert core.pipeline.counters["accepted"] == 9
    assert core.spool.checkpoint() == core.spool.size()


def test_version_consistency_rc():
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    from raneen_smdr import VERSION
    # Single source: VERSION in src/raneen_smdr/__init__.py only.
    assert VERSION
    installer = (root / "packaging" / "installer.iss").read_text()
    assert VERSION not in installer  # passed by CI, never hardcoded
    assert "#ifndef AppVersion" in installer
    assert "RaneenSMDR-Setup-v{#AppVersion}-x64" in installer
    assert "LicenseFile=..\\LICENSE.txt" in installer
    workflow = (root / "docs" / "build-windows-workflow.yml").read_text()
    assert "RaneenSMDR-Setup-*-x64.exe" in workflow
    assert "zipball/${{ github.sha }}" in workflow
    assert "name: RaneenSMDR-windows-rc" in workflow  # no slash in name
    assert "prepare_build.py" in workflow
    assert '"/DAppVersion=$env:APP_VERSION"' in workflow
    pyproject = (root / "pyproject.toml").read_text()
    assert 'dynamic = ["version"]' in pyproject
    assert 'attr = "raneen_smdr.VERSION"' in pyproject
    version_info = (root / "packaging" / "version_info.txt").read_text()
    assert VERSION in version_info  # generated by prepare_build.py


def test_installer_waits_for_service_stop():
    """sc.exe stop is fire-and-forget: installer must poll STOPPED
    (500 ms, up to 30 s) before copying files on upgrade and before
    removing the service on uninstall (rc.5 audit 2026-12-26)."""
    import pathlib
    root = pathlib.Path(__file__).parent.parent
    iss = (root / "packaging" / "installer.iss").read_text()
    assert "CloseApplications=yes" in iss
    # Wait helper: real state query + bounded poll.
    assert 'findstr /C:"STOPPED"' in iss
    assert "for Attempt := 1 to 60 do" in iss  # 60 x 500 ms = 30 s
    assert "Sleep(500)" in iss
    assert "function StopServiceAndWait" in iss
    # Upgrade: PrepareToInstall waits and aborts on timeout.
    prep = iss.split("function PrepareToInstall", 1)[1].split(
        "procedure CurStepChanged", 1)[0]
    assert "StopServiceAndWait" in prep
    assert "did not stop within" in prep
    # Uninstall: wait completes before service removal, in code order.
    un = iss.split("procedure CurUninstallStepChanged", 1)[1]
    assert un.index("StopServiceAndWait") < un.index("'remove'")
    # No fire-and-forget stop/remove left in [UninstallRun].
    assert "RunOnceId" not in iss
