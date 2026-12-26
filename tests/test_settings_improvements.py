"""Settings improvements (owner spec 2026-12-26): account separation,
connection validation/test reasons, general display options, data
retention/backup safety, dialog theme contrast."""
import base64
import os
import socket
from datetime import datetime, timedelta, timezone

import pytest

from raneen_smdr.auth import password_strength, validate_username
from raneen_smdr.collector import classify_bind_error, test_bind as probe_bind
from raneen_smdr.service_core import ServiceCore, validate_config
from raneen_smdr.timeutil import format_datetime
from raneen_smdr.ui.i18n import STRINGS
from raneen_smdr.ui.settings_state import format_bytes, valid_ip
from raneen_smdr.ui.theme import TOKENS, stylesheet

PASSWORD = "correct horse battery"


@pytest.fixture()
def core(tmp_path):
    service = ServiceCore(str(tmp_path))
    result = service.handle("setup.initialize", {
        "username": "admin", "password": PASSWORD,
        "config": {"mode": "receive", "pbx_ip": "127.0.0.1",
                   "bind_ip": "127.0.0.1", "port": 0}}, None)
    # port 0 is invalid; use a free port instead
    if not result.get("ok"):
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        result = service.handle("setup.initialize", {
            "username": "admin", "password": PASSWORD,
            "config": {"mode": "receive", "pbx_ip": "127.0.0.1",
                       "bind_ip": "127.0.0.1", "port": port}}, None)
    assert result.get("ok"), result
    yield service
    service.stop()


def login(core):
    return core.handle("auth.login", {"username": "admin",
                                      "password": PASSWORD},
                       None)["token"]


# -- pure helpers ---------------------------------------------------------

def test_format_bytes_units():
    assert format_bytes(512) == "512 B"
    assert format_bytes(4096) == "4.00 KB"
    assert format_bytes(5 * 1024 ** 2) == "5.00 MB"
    assert format_bytes(3 * 1024 ** 3) == "3.00 GB"
    assert format_bytes(None) == "0 B"


def test_valid_ip_rules():
    assert valid_ip("192.168.1.10")
    assert not valid_ip("999.1.1.1")
    assert not valid_ip("0.0.0.0")
    assert valid_ip("0.0.0.0", allow_unspecified=True)
    assert not valid_ip("pbx.local")


def test_password_strength_rules():
    weak = password_strength("short", "admin")
    assert weak["level"] == "weak" and not weak["acceptable"]
    strong = password_strength("Correct-Horse-42!", "admin")
    assert strong["level"] in ("good", "strong")
    assert strong["acceptable"] and all(strong["rules"].values())
    assert not password_strength("adminadmin12", "adminadmin12")[
        "rules"]["not_username"]
    assert validate_username("ab") == "INVALID_USERNAME"
    assert validate_username("a b c") == "INVALID_USERNAME"
    assert validate_username("operator1") is None


def test_format_datetime_display_zone_and_format():
    assert format_datetime("2026-12-26T08:00:00Z",
                           "dd/MM/yyyy hh:mm AP",
                           "Asia/Riyadh") == "26/12/2026 11:00 AM"
    assert format_datetime(None) == "—"
    assert format_datetime("not-a-date") == "not-a-date"


def test_i18n_parity_and_actionable_errors():
    assert set(STRINGS["ar"]) == set(STRINGS["en"])
    for code in ("PORT_IN_USE", "BIND_IP_NOT_LOCAL", "CONNECT_REFUSED",
                 "CONNECT_TIMEOUT", "CHECKSUM_MISMATCH",
                 "RETENTION_CONFIRM_REQUIRED"):
        for lang in ("ar", "en"):
            text = STRINGS[lang][f"err_{code}"]
            assert len(text) > 30  # says what to do, not just "error"


def _contrast(fg, bg):
    def lum(hex_color):
        rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
               for c in rgb]
        return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]
    hi, lo = sorted((lum(fg), lum(bg)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_dialog_theme_both_modes_contrast():
    """Owner defect: black QMessageBox with navy text. Dialogs get
    explicit surface+ink in both modes, AA contrast."""
    for mode in ("light", "dark"):
        css = stylesheet(mode)
        assert "QMessageBox" in css and "QFileDialog" in css
        assert TOKENS[mode]["surface"] in css
        assert _contrast(TOKENS[mode]["text"],
                         TOKENS[mode]["surface"]) >= 4.5
        assert _contrast(TOKENS[mode]["text"],
                         TOKENS[mode]["raised"]) >= 4.5


def test_validate_config_new_fields():
    base = {"mode": "receive", "pbx_ip": "10.0.0.1", "port": 9000,
            "bind_ip": "0.0.0.0"}
    assert validate_config(base) is None
    assert validate_config({**base, "mode": "connect",
                            "pbx_ip": ""}) == "PBX_IP_REQUIRED"
    assert validate_config({**base, "retention_days": 45}) \
        == "INVALID_RETENTION"
    assert validate_config({**base, "default_page_size": 33}) \
        == "INVALID_PAGE_SIZE"
    assert validate_config({**base, "backup_schedule": "hourly"}) \
        == "INVALID_BACKUP_SCHEDULE"
    logo = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 10).decode()
    assert validate_config({**base, "company_logo_b64": logo}) is None
    assert validate_config({**base, "company_logo_b64": "aGVsbG8="}) \
        == "INVALID_LOGO"


# -- service behaviour ------------------------------------------------------

def test_account_username_separate_from_password(core):
    token = login(core)
    assert core.handle("auth.me", {}, token)["username"] == "admin"
    bad = core.handle("auth.change_username", {
        "current_password": "wrong password here",
        "new_username": "operator"}, token)
    assert bad["error"] == "INVALID_CREDENTIALS"
    ok = core.handle("auth.change_username", {
        "current_password": PASSWORD, "new_username": "operator"}, token)
    assert ok["ok"]
    assert core.handle("auth.me", {}, token)["username"] == "operator"
    # password unchanged, old username no longer logs in
    assert not core.handle("auth.login", {
        "username": "admin", "password": PASSWORD}, None)["ok"]
    assert core.handle("auth.login", {
        "username": "operator", "password": PASSWORD}, None)["ok"]
    same = core.handle("auth.change_password", {
        "current": PASSWORD, "new": PASSWORD}, token)
    assert same["error"] == "PASSWORD_UNCHANGED"


def test_bind_error_classification_windows():
    # Windows CI rc.5: bind probe on a taken ephemeral port failed
    # as PORT_PERMISSION_DENIED. Root cause: Python translates WSA
    # codes into POSIX-like errno (10013 -> 13) and keeps the
    # original only in OSError.winerror, so errno-only
    # classification mistook a taken port for POSIX EACCES.
    # (errno, port, winerror) triples as Python actually raises:
    assert classify_bind_error(13, 9000, 10013) == "PORT_IN_USE"
    assert classify_bind_error(13, 80, 10013) == "PORT_PERMISSION_DENIED"
    assert classify_bind_error(98, 9000, 10048) == "PORT_IN_USE"
    assert classify_bind_error(99, 9000, 10049) == "BIND_IP_NOT_LOCAL"
    # POSIX (no winerror):
    assert classify_bind_error(98, 9000) == "PORT_IN_USE"
    assert classify_bind_error(13, 80) == "PORT_PERMISSION_DENIED"
    assert classify_bind_error(99, 9000) == "BIND_IP_NOT_LOCAL"
    # Real probe against a held ephemeral port (the CI scenario):
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        ok, detail = probe_bind("127.0.0.1", blocker.getsockname()[1])
        assert not ok and detail == "PORT_IN_USE"
    finally:
        blocker.close()


def test_connection_test_reasons_without_disrupting(core):
    token = login(core)
    port = core.config["port"]
    listening = core.handle("collector.test", {
        "mode": "receive", "pbx_ip": "127.0.0.1",
        "bind_ip": "127.0.0.1", "port": port}, token)
    assert listening["ok"] and listening["detail"] == "already_listening"
    # port held by another program
    blocker = socket.socket()
    blocker.bind(("127.0.0.1", 0))
    blocker.listen(1)
    try:
        taken = core.handle("collector.test", {
            "mode": "receive", "pbx_ip": "127.0.0.1",
            "bind_ip": "127.0.0.1",
            "port": blocker.getsockname()[1]}, token)
        assert taken["error"] == "PORT_IN_USE"
    finally:
        blocker.close()
    not_local = core.handle("collector.test", {
        "mode": "receive", "pbx_ip": "127.0.0.1",
        "bind_ip": "203.0.113.7", "port": port}, token)
    assert not_local["error"] == "BIND_IP_NOT_LOCAL"
    refused = core.handle("collector.test", {
        "mode": "connect", "pbx_ip": "127.0.0.1", "port": 1}, token)
    assert refused["error"] in ("CONNECT_REFUSED",
                                "PORT_PERMISSION_DENIED",
                                "CONNECT_FAILED")
    # collector untouched by all of the above
    assert core.collector is not None
    assert core.collector.stats.state == "listening"
    ips = core.handle("net.local_ips", {}, token)["ips"]
    assert "127.0.0.1" in ips


def test_retention_needs_confirmation_and_backs_up_first(core):
    token = login(core)
    # general save cannot smuggle retention in
    core.handle("config.apply", {"retention_days": 30,
                                 "company_name": "Opra"}, token)
    assert core.config["retention_days"] == 0
    refused = core.handle("data.retention_apply", {"days": 30}, token)
    assert refused["error"] == "RETENTION_CONFIRM_REQUIRED"
    assert core.config["retention_days"] == 0
    ok = core.handle("data.retention_apply",
                     {"days": 30, "confirm": True}, token)
    assert ok["ok"] and ok["backup_filename"]
    assert os.path.isfile(os.path.join(core.backups_dir,
                                       ok["backup_filename"]))
    assert core.config["retention_days"] == 30
    back = core.handle("data.retention_apply", {"days": 0}, token)
    assert back["ok"] and core.config["retention_days"] == 0


def test_scheduled_backup_and_last_backup_recorded(core):
    token = login(core)
    assert core.handle("data.backup_schedule",
                       {"schedule": "daily"}, token)["ok"]
    now = datetime.now(timezone.utc)
    assert core.maybe_scheduled_backup(now) is True
    stats = core.handle("data.stats", {}, token)
    assert stats["last_backup"]["kind"] == "scheduled"
    assert stats["backup_schedule"] == "daily"
    assert stats["db_path"].endswith("smdr.sqlite3")
    assert "oldest_record_utc" in stats
    # not due again within the interval
    assert core.maybe_scheduled_backup(now + timedelta(hours=2)) is False
    assert core.maybe_scheduled_backup(now + timedelta(days=2)) is True


def test_verify_backup_before_restore_and_pre_restore_kept(core, tmp_path):
    import shutil
    token = login(core)
    made = core.handle("data.backup", {}, token)
    assert made["ok"]
    staged = os.path.join(core.staging_dir, "candidate.sqlite3")
    shutil.copyfile(made["path"], staged)
    shutil.copyfile(made["path"] + ".manifest.json",
                    staged + ".manifest.json")
    details = core.handle("data.verify_backup",
                          {"filename": "candidate.sqlite3"}, token)
    assert details["ok"] and details["legs"] == 0
    assert details["manifest"]["sha256"]
    # corrupt candidate is rejected at verify, data untouched
    bad = os.path.join(core.staging_dir, "bad.sqlite3")
    with open(bad, "wb") as fh:
        fh.write(b"not a database at all")
    rejected = core.handle("data.verify_backup",
                           {"filename": "bad.sqlite3"}, token)
    assert not rejected["ok"] and rejected["error"]
    restored = core.handle("data.restore",
                           {"filename": "candidate.sqlite3"}, token)
    assert restored["ok"], restored
    assert restored["pre_restore_backup"]
    assert os.path.isfile(restored["pre_restore_backup"])
    assert "pre-restore" in restored["pre_restore_backup"]


def test_general_display_config_roundtrip(core):
    token = login(core)
    logo = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"x" * 10).decode()
    result = core.handle("config.apply", {
        "company_name": "Opra Solutions", "company_logo_b64": logo,
        "datetime_format": "dd/MM/yyyy HH:mm",
        "default_page_size": 25, "auto_refresh": True,
        "auto_refresh_seconds": 60, "display_timezone": "Asia/Dubai"},
        token)
    assert result["ok"], result
    config = core.handle("config.get", {}, token)["config"]
    assert config["default_page_size"] == 25
    assert config["auto_refresh"] is True
    assert config["company_logo_b64"] == logo


# -- UI (Qt offscreen) -------------------------------------------------------

try:
    from PySide6.QtWidgets import QApplication, QMessageBox
    _QT = True
except Exception:
    _QT = False

pytestmark_ui = pytest.mark.skipif(not _QT, reason="Qt unavailable")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytestmark_ui
def test_settings_ui_groups_strength_and_dialog_theme(qapp, core):
    from raneen_smdr.ui.main_window import LocalBackend, MainWindow
    win = MainWindow(LocalBackend(core))
    win.login_user.setText("admin")
    win.login_pass.setText(PASSWORD)
    win.do_login()
    assert win.authenticated
    win.show()
    win.show_page("settings")
    win.tabs.setCurrentIndex(1)
    assert win.acc_current_user.text() == "admin"
    assert win.acc_current_user.isReadOnly()
    # mode fields: bind only in receive
    assert win.cfg_bind.isVisibleTo(win)
    win.cfg_mode.setCurrentIndex(
        win.cfg_mode.findData("connect"))
    assert not win.cfg_bind.isVisibleTo(win)
    win.cfg_mode.setCurrentIndex(win.cfg_mode.findData("receive"))
    # strength meter + match
    win.acc_new.setText("Correct-Horse-42!")
    win.acc_confirm.setText("different")
    assert win.strength_bar.value() >= 5
    assert "✗" in win.match_label.text()
    win.acc_confirm.setText("Correct-Horse-42!")
    assert "✓" in win.match_label.text()
    # show/hide toggle
    from PySide6.QtWidgets import QLineEdit
    assert win.acc_new.echoMode() == QLineEdit.EchoMode.Password
    win._show_toggles[2].setChecked(True)
    assert win.acc_new.echoMode() == QLineEdit.EchoMode.Normal
    # data tab facts
    assert "KB" in win._data_values["db_size"].text() \
        or "B" in win._data_values["db_size"].text()
    assert win._data_values["db_path"].text().endswith("smdr.sqlite3")
    assert win.retention.count() == 5
    # dialogs inherit app stylesheet in both modes
    for mode in ("light", "dark"):
        win.apply_appearance(mode)
        assert "QMessageBox" in qapp.styleSheet()
        box = QMessageBox(win)
        box.setText("probe")
        assert box.styleSheet() == ""  # inherits app-level sheet
    win.close()
