"""First-run gating, auth lock, timezone dropdown, friendly errors.

Owner screenshots 2026-12-25: fresh install showed login (unknown
credentials) instead of setup, Settings/Call Logs were reachable
without login, service-unavailable was raw/truncated, timezone was
free text, port rendered Arabic-Indic digits.
"""
import pytest

from raneen_smdr.service_core import ServiceCore, validate_config
from raneen_smdr.timeutil import (
    available_timezones, is_valid_timezone, system_timezone)

try:
    from PySide6.QtWidgets import QApplication, QComboBox
    HAS_QT_WIDGETS = True
except Exception:  # libEGL absent in some Linux VMs
    HAS_QT_WIDGETS = False

needs_qt = pytest.mark.skipif(not HAS_QT_WIDGETS,
                              reason="QtWidgets unavailable (libEGL)")


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def fresh_core(tmp_path):
    return ServiceCore(str(tmp_path / "data"))


# -- core: first-run state -------------------------------------------------
def test_health_requires_setup_until_account_exists(tmp_path):
    core = fresh_core(tmp_path)
    try:
        health = core.handle("health.get", {}, None)
        assert health["setup_required"] is True
        assert health["account_exists"] is False
        assert health["configured"] is False
        # No data/settings operation is reachable pre-setup/login.
        for op in ("calls.query", "config.get", "collector.status",
                    "data.stats"):
            assert core.handle(op, {}, None)["error"] == "AUTH_REQUIRED"
    finally:
        core.stop()


def test_failed_setup_rolls_back_account(tmp_path):
    core = fresh_core(tmp_path)
    try:
        bad = core.handle("setup.initialize", {
            "username": "admin", "password": "correct horse battery",
            "config": {"mode": "receive", "pbx_ip": "999.1.1.1",
                       "port": 9000}}, None)
        assert bad["ok"] is False
        assert core.auth.account_exists() is False  # wizard can retry
        good = core.handle("setup.initialize", {
            "username": "admin", "password": "correct horse battery",
            "config": {"mode": "receive", "pbx_ip": "",
                       "port": 9000, "company_name": "Acme"}}, None)
        assert good["ok"] is True
        health = core.handle("health.get", {}, None)
        assert health["setup_required"] is False
        assert health["configured"] is True
        again = core.handle("setup.initialize", {
            "username": "x", "password": "correct horse battery",
            "config": {}}, None)
        assert again["error"] == "ALREADY_CONFIGURED"
    finally:
        core.stop()


def test_timezone_validation_and_system_default():
    assert is_valid_timezone("Asia/Riyadh")
    assert not is_valid_timezone("Asia/Rittttttttt")
    assert not is_valid_timezone("")
    assert system_timezone() in available_timezones()
    base = {"mode": "receive", "port": 9000, "pbx_ip": "",
            "bind_ip": "0.0.0.0"}
    assert validate_config({**base, "pbx_timezone": "Nope/Zone"}) \
        == "INVALID_TIMEZONE"
    assert validate_config({**base, "pbx_timezone": system_timezone(),
                            "display_timezone": "UTC"}) is None
    assert validate_config({**base, "port": 70000}) == "INVALID_PORT"


# -- UI: gating -------------------------------------------------------------
@needs_qt
def test_first_run_shows_setup_not_login(qapp, tmp_path):
    core = fresh_core(tmp_path)
    try:
        from raneen_smdr.ui.main_window import LocalBackend, MainWindow
        window = MainWindow(LocalBackend(core), lang="ar")
        assert window.stack.currentWidget() is window.setup_page
        assert not window.nav_logs.isVisible()
        assert not window.nav_settings.isVisible()
        assert not window.logout_btn.isVisible()
        # Nav clicks / direct calls cannot bypass the gate.
        window.show_page("settings")
        assert window.stack.currentWidget() is window.setup_page
        window.show_page("logs")
        assert window.stack.currentWidget() is window.setup_page
        # Timezone is a dropdown defaulting to the system zone.
        assert isinstance(window.setup_tz, QComboBox)
        assert not window.setup_tz.isEditable()
        assert window.setup_tz.currentText() == system_timezone()
        assert window.setup_tz.count() > 100
        # Port uses Western digits locale.
        assert window.setup_port.locale().name().startswith("en")
        assert window.setup_port.value() == 9000
    finally:
        core.stop()


@needs_qt
def test_setup_then_login_then_lock_on_logout(qapp, tmp_path):
    core = fresh_core(tmp_path)
    try:
        from raneen_smdr.ui.main_window import LocalBackend, MainWindow
        window = MainWindow(LocalBackend(core), lang="ar")
        window.setup_company.setText("شركة الاختبار")
        window.setup_user.setText("admin")
        window.setup_pass.setText("correct horse battery")
        window.setup_confirm.setText("correct horse battery")
        window.do_setup()
        assert window.stack.currentWidget() is window.login_page
        assert core.config["company_name"] == "شركة الاختبار"
        # Still locked before login.
        window.show_page("settings")
        assert window.stack.currentWidget() is window.login_page
        window.login_user.setText("admin")
        window.login_pass.setText("wrong password here")
        window.do_login()
        assert window.stack.currentWidget() is window.login_page
        assert "INVALID" not in window.login_error.text()
        window.login_pass.setText("correct horse battery")
        window.do_login()
        assert window.authenticated
        assert window.stack.currentWidget() is window.logs_page
        assert not window.nav_settings.isHidden()
        window.show_page("settings")
        assert window.stack.currentWidget() is window.settings_page
        assert isinstance(window.cfg_tz, QComboBox)
        assert isinstance(window.gen_tz, QComboBox)
        window.logout()
        assert not window.authenticated
        assert window.stack.currentWidget() is window.login_page
        assert window.table.rowCount() == 0
        window.show_page("logs")
        assert window.stack.currentWidget() is window.login_page
    finally:
        core.stop()


@needs_qt
def test_service_unavailable_friendly_retry_and_lock(qapp):
    from raneen_smdr.ui.main_window import MainWindow

    class DownBackend:
        def __init__(self, code):
            self.code = code

        def call(self, op, params=None):
            return {"ok": False, "error": self.code}

    window = MainWindow(DownBackend("SERVICE_UNAVAILABLE"), lang="ar")
    assert window.stack.currentWidget() is window.login_page
    assert "SERVICE_UNAVAILABLE" not in window.login_error.text()
    assert "إعادة المحاولة" in window.retry_btn.text()
    assert window.retry_btn.isVisible() or not window.retry_btn.isHidden()
    assert not window.login_btn.isEnabled()
    assert window.service_badge.text() == "الخدمة: متوقفة"  # owner status model: Stopped
    window.show_page("settings")
    assert window.stack.currentWidget() is window.login_page
    # Friendly mapping never leaks raw codes.
    for code in ("SERVICE_UNAVAILABLE", "INVALID_TIMEZONE",
                 "CONNECT_FAILED: 10061", "WHATEVER_NEW"):
        assert code.split(":")[0] not in window.error_text(code)

    denied = MainWindow(DownBackend("SERVICE_ACCESS_DENIED"), lang="ar")
    assert "تسجيل الخروج" in denied.login_error.text() or \
        "سجّل الخروج" in denied.login_error.text()
