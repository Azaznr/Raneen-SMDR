"""Call Logs auto-update (owner: why press Refresh?) + PBX
clock-drift banner. Polling must reload once per new record,
never flicker on unchanged data, pause under dialogs/export,
and preserve page/filters/scroll/selection."""
import pytest

from raneen_smdr.ui.log_state import clock_drift_date, records_signature


def status(legs=8, newest="2006-12-27T08:47:50.000000Z",
           received="2026-12-27T09:11:21.543617Z", state="listening"):
    return {"ok": True, "state": state, "last_received_utc": received,
            "db": {"legs": legs, "newest_record_utc": newest,
                   "last_received_utc": received}}


def test_clock_drift_2006_pbx():
    assert clock_drift_date(status()) == "2006-12-27"


def test_clock_drift_quiet_weekend_is_not_drift():
    # Old records received old: clocks agree, no warning.
    old = status(newest="2026-12-20T08:00:00Z",
                 received="2026-12-20T08:01:00Z")
    assert clock_drift_date(old) is None
    assert clock_drift_date(status(
        newest="2026-12-27T08:00:00Z",
        received="2026-12-27T09:00:00Z")) is None
    assert clock_drift_date({"db": {}}) is None
    assert clock_drift_date(None) is None


def test_records_signature_changes_only_with_records():
    assert records_signature(status()) == records_signature(status())
    assert records_signature(status(legs=9)) != \
        records_signature(status())
    assert records_signature(None) == (None, None)


def test_default_config_auto_refresh_on_5s():
    from raneen_smdr.service_core import DEFAULT_CONFIG, validate_config
    assert DEFAULT_CONFIG["auto_refresh"] is True
    assert DEFAULT_CONFIG["auto_refresh_seconds"] == 5
    assert validate_config({**DEFAULT_CONFIG}) is None


def test_existing_install_migrates_on_once_then_respects_off(tmp_path):
    from raneen_smdr.db import Database
    from raneen_smdr.service_core import ServiceCore
    data = str(tmp_path / "data")
    core = ServiceCore(data)
    try:
        # Simulate an install created with the old OFF/30 default.
        core.db.set_setting("config", {
            **core.config, "auto_refresh": False,
            "auto_refresh_seconds": 30,
            "auto_refresh_default_applied": False})
    finally:
        core.db.close()
    core = ServiceCore(data)
    try:
        assert core.config["auto_refresh"] is True
        assert core.config["auto_refresh_seconds"] == 5
        # Explicit off after migration is preserved.
        core.db.set_setting("config", {
            **core.config, "auto_refresh": False})
    finally:
        core.db.close()
    core = ServiceCore(data)
    try:
        assert core.config["auto_refresh"] is False
    finally:
        core.db.close()


pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


ROW = {"id": 1, "pbx_call_id": "1000251", "direction": "incoming",
       "caller": "0555000111", "called": "101", "dialed": "101",
       "party1_device": "T14", "party1_name": "",
       "party2_device": "E101", "party2_name": "Reception",
       "start_original": "2006/12/27 11:47:50", "ring_s": 12,
       "connected_s": 204, "hold_s": 15, "park_s": 0,
       "status": "connected", "parse_state": "accepted",
       "continuation": 0, "time_quality": "verified",
       "received_utc": "2026-12-27T09:11:21Z", "raw_record": "x"}


class FakeBackend:
    def __init__(self):
        self.rows = [dict(ROW)]
        self.state = "listening"
        self.queries = 0
        self.config = {"auto_refresh": True, "auto_refresh_seconds": 5}

    def call(self, op, params=None):
        params = params or {}
        if op == "health.get":
            return {"ok": True, "setup_required": False,
                    "account_exists": True, "state": self.state}
        if op == "auth.login":
            return {"ok": True, "token": "t"}
        if op == "config.get":
            return {"ok": True, "config": self.config}
        if op == "calls.query":
            self.queries += 1
            page, size = params["page"], params["page_size"]
            start = (page - 1) * size
            return {"ok": True, "total": len(self.rows), "page": page,
                    "page_size": size,
                    "rows": self.rows[start:start + size]}
        if op == "calls.summary":
            return {"ok": True, "total_records": len(self.rows),
                    "incoming": len(self.rows), "outgoing": 0,
                    "internal": 0, "not_connected": 0}
        if op == "collector.status":
            return status(legs=len(self.rows), state=self.state)
        return {"ok": True}


def logged_in(qapp, backend, lang="ar"):
    from raneen_smdr.ui.main_window import MainWindow
    window = MainWindow(backend, lang=lang)
    window.login_user.setText("admin")
    window.login_pass.setText("x")
    window.do_login()
    assert window.stack.currentWidget() is window.logs_page
    return window


def test_poll_reloads_once_on_new_record_no_flicker(qapp):
    backend = FakeBackend()
    window = logged_in(qapp, backend)
    assert window._auto_refresh is True
    assert window._auto_timer.isActive()
    assert window._auto_timer.interval() == 5000
    assert window.table.rowCount() == 1
    queries = backend.queries
    window._auto_refresh_logs()  # unchanged: status poll only
    window._auto_refresh_logs()
    assert backend.queries == queries
    # New record arrives in the collector: appears by itself.
    backend.rows.insert(0, {**ROW, "id": 2, "caller": "0555000222"})
    backend.state = "connected"
    window._auto_refresh_logs()
    assert backend.queries == queries + 1
    assert window.table.rowCount() == 2
    assert window.kpis["total_records"][0].text() == "2"
    assert "متصل" in window.pbx_badge.text()
    assert "12:11" in window.status_label.text() or \
        "09:11" in window.status_label.text()
    window._auto_refresh_logs()  # settled again
    assert backend.queries == queries + 1


def test_poll_pauses_during_export_and_modal(qapp, monkeypatch):
    from PySide6.QtWidgets import QApplication, QDialog
    backend = FakeBackend()
    window = logged_in(qapp, backend)
    backend.rows.insert(0, {**ROW, "id": 2})
    queries = backend.queries
    window._exporting = True
    window._auto_refresh_logs()
    assert backend.queries == queries
    window._exporting = False
    dialog = QDialog(window)
    monkeypatch.setattr(QApplication, "activeModalWidget",
                        staticmethod(lambda: dialog))
    window._auto_refresh_logs()
    assert backend.queries == queries
    monkeypatch.undo()
    window._auto_refresh_logs()  # catches up after pause
    assert backend.queries == queries + 1
    assert window.table.rowCount() == 2


def test_auto_reload_preserves_selection_and_filter(qapp):
    backend = FakeBackend()
    backend.rows = [{**ROW, "id": 1}, {**ROW, "id": 2,
                                        "caller": "0555000222"}]
    window = logged_in(qapp, backend)
    window.f_extension.setText("101")
    window.table.selectRow(1)  # id=2
    backend.rows.insert(0, {**ROW, "id": 3, "caller": "0555000333"})
    window._auto_refresh_logs()
    assert window.table.rowCount() == 3
    assert window.rows[window.table.currentRow()]["id"] == 2
    assert window.f_extension.text() == "101"
    assert window.page == 1


def test_clock_drift_banner_ar_en(qapp):
    backend = FakeBackend()
    window = logged_in(qapp, backend)
    assert window.clock_banner.isVisibleTo(window.logs_page)
    assert "2006-12-27" in window.clock_banner.text()
    assert "ساعة السنترال" in window.clock_banner.text()
    window.apply_language("en")
    assert "PBX clock" in window.clock_banner.text()
    assert "2006-12-27" in window.clock_banner.text()
    assert "date filter" in window.clock_banner.text()


def test_auto_refresh_off_setting_respected(qapp):
    backend = FakeBackend()
    backend.config = {"auto_refresh": False, "auto_refresh_seconds": 5}
    window = logged_in(qapp, backend)
    assert window._auto_refresh is False
    assert not window._auto_timer.isActive()
    backend.rows.insert(0, {**ROW, "id": 2})
    queries = backend.queries
    window._auto_refresh_logs()
    assert backend.queries == queries
