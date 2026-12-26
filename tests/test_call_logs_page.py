"""Call Logs main page: pagination, separated service/PBX status,
distinguished empty states, filter labels, record details dialog."""
import pytest

from raneen_smdr.ui.log_state import (empty_state, format_duration,
                                      pagination, pbx_badge_key,
                                      service_badge_key)


# -- pure state rules -----------------------------------------------------

def test_pagination_zero_records():
    state = pagination(0, 17, 50)  # owner bug: page 17 of 1-0
    assert state == {"total": 0, "page": 1, "pages": 1,
                     "prev_enabled": False, "next_enabled": False}


def test_pagination_clamps_and_bounds():
    assert pagination(120, 99, 50)["page"] == 3
    assert pagination(120, 1, 50)["prev_enabled"] is False
    assert pagination(120, 1, 50)["next_enabled"] is True
    assert pagination(120, 3, 50)["next_enabled"] is False
    assert pagination(50, 1, 50)["next_enabled"] is False


def test_service_and_pbx_states_are_separate():
    assert service_badge_key(True) == "service_running"
    assert service_badge_key(False) == "service_stopped"
    assert pbx_badge_key("connected") == "pbx_connected"
    assert pbx_badge_key("listening") == "pbx_listening"
    assert pbx_badge_key("unconfigured") == "pbx_not_configured"
    for failed in ("reconnecting", "degraded", "stopped", "weird"):
        assert pbx_badge_key(failed) == "pbx_failed"


def test_empty_state_distinctions():
    assert empty_state(loading=True) == "loading"
    assert empty_state(service_reachable=False) == "unreachable"
    assert empty_state(collector_state="unconfigured",
                       filtered_total=0, db_total=0) == "not_configured"
    assert empty_state(collector_state="listening",
                       filtered_total=0, db_total=0) == "no_records"
    assert empty_state(collector_state="listening",
                       filtered_total=0, db_total=9) == "no_match"
    assert empty_state(collector_state="listening",
                       filtered_total=3, db_total=9) is None


def test_format_duration():
    assert format_duration(204) == "00:03:24"
    assert format_duration(12) == "00:00:12"
    assert format_duration(None) == "—"


# -- UI integration (Qt offscreen) ----------------------------------------

pytest.importorskip("PySide6")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    yield app


class FakeBackend:
    """Scripted backend: no service, no DB, exact responses."""

    def __init__(self, total=0, db_total=0, state="listening",
                 rows=None, query_error=None):
        self.total, self.db_total = total, db_total
        self.state, self.rows = state, rows or []
        self.query_error = query_error

    def call(self, op, params=None):
        params = params or {}
        if op == "health.get":
            return {"ok": True, "setup_required": False,
                    "account_exists": True, "state": self.state}
        if op == "auth.login":
            return {"ok": True, "token": "t"}
        if op == "calls.query":
            if self.query_error:
                return {"ok": False, "error": self.query_error}
            page, size = params["page"], params["page_size"]
            start = (page - 1) * size
            return {"ok": True, "total": self.total, "page": page,
                    "page_size": size,
                    "rows": self.rows[start:start + size]}
        if op == "calls.summary":
            return {"ok": True, "total_records": self.total,
                    "incoming": self.total, "outgoing": 0,
                    "internal": 0, "not_connected": 0}
        if op == "collector.status":
            return {"ok": True, "state": self.state,
                    "last_received_utc": None,
                    "db": {"legs": self.db_total}}
        if op == "calls.detail":
            return {"ok": True, "detail": self.rows[0]}
        return {"ok": True}


def logged_in_window(qapp, backend, lang="ar"):
    from raneen_smdr.ui.main_window import MainWindow
    window = MainWindow(backend, lang=lang)
    window.login_user.setText("admin")
    window.login_pass.setText("x")
    window.do_login()
    assert window.stack.currentWidget() is window.logs_page
    return window


def test_empty_zero_records_pagination_and_state(qapp):
    window = logged_in_window(qapp, FakeBackend(total=0, db_total=0))
    window.page = 17
    window.refresh_logs()
    assert window.page_label.text() == "0 سجل"
    assert not window.prev_btn.isEnabled()
    assert not window.next_btn.isEnabled()
    assert window.table_stack.currentWidget() is window.empty_card
    assert window._empty_kind == "no_records"
    # Service running, PBX listening: two different badges.
    assert "تعمل" in window.service_badge.text()
    assert "بانتظار اتصال السنترال" in window.pbx_badge.text()


def test_no_match_vs_not_configured_vs_unreachable(qapp):
    window = logged_in_window(
        qapp, FakeBackend(total=0, db_total=9, state="connected"))
    assert window._empty_kind == "no_match"
    assert window.empty_action.isVisibleTo(window.empty_card)
    assert "متصل" in window.pbx_badge.text()

    window2 = logged_in_window(
        qapp, FakeBackend(total=0, db_total=0, state="unconfigured"))
    assert window2._empty_kind == "not_configured"
    assert "غير مُعد" in window2.pbx_badge.text()
    assert window2.empty_badge.text() == "غير مُعد"

    backend = FakeBackend(total=0, db_total=0,
                          query_error="SERVICE_UNAVAILABLE")
    window3 = logged_in_window(qapp, backend)
    assert window3._empty_kind == "unreachable"
    assert "متوقفة" in window3.service_badge.text()
    assert "فشل الاتصال" in window3.pbx_badge.text()
    assert window3.authenticated  # retry in place, no forced logout
    assert window3.page_label.text() == "0 سجل"


def test_filter_labels_above_fields_western_dates(qapp):
    window = logged_in_window(qapp, FakeBackend())
    for key in ("extension", "phone", "from", "to", "direction",
                "status", "min_duration", "max_duration"):
        assert window._filter_labels[key].text()
    assert window.f_from.displayFormat() == "yyyy-MM-dd"
    assert window.f_from.locale().name().startswith("en")
    assert window.f_min.prefix() == ""  # label above, not in field
    window.apply_language("en")
    assert window._filter_labels["extension"].text() == "Extension"
    assert window.page_label.text() == "0 records"
    assert "Running" in window.service_badge.text()
    assert "Listening" in window.pbx_badge.text()


ROW = {"id": 1, "pbx_call_id": "1000251", "direction": "incoming",
       "caller": "0555000111", "called": "101", "dialed": "101",
       "party1_device": "T14", "party1_name": "",
       "party2_device": "E101", "party2_name": "Reception",
       "start_original": "2026/12/26 10:42:08", "ring_s": 12,
       "connected_s": 204, "hold_s": 15, "park_s": 0,
       "status": "connected", "parse_state": "accepted",
       "continuation": 0, "time_quality": "verified",
       "received_utc": "2026-12-26T07:45:47Z",
       "raw_record": "2026/12/26 10:42:08,00:03:24,12,0555000111"}


def test_detail_dialog_model_and_copy(qapp):
    from PySide6.QtWidgets import QApplication, QLabel
    window = logged_in_window(
        qapp, FakeBackend(total=1, db_total=1, rows=[ROW]))
    assert window.table_stack.currentWidget() is window.table
    dialog = window.build_detail_dialog(ROW)
    texts = [label.text() for label in dialog.findChildren(QLabel)]
    for expected in ("تفاصيل سجل المكالمة", "1000251", "وارد",
                     "0555000111", "101", "10:42:08", "00:00:12",
                     "00:03:24", "00:00:15", "صالح", "متصلة"):
        assert any(expected in text for text in texts), expected
    # Raw record collapsed until expanded.
    assert not dialog.extra_section.isVisibleTo(dialog)
    dialog.extra_toggle.setChecked(True)
    assert dialog.extra_section.isVisibleTo(dialog)
    assert "0555000111" in dialog.raw_text.toPlainText()
    dialog.copy_btn.click()
    copied = QApplication.clipboard().text()
    assert "1000251" in copied and "Raw Record" in copied
    dialog.close()


def test_detail_raw_record_from_db(tmp_path):
    """calls.detail carries the original SMDR payload text."""
    from raneen_smdr.db import Database
    from raneen_smdr.parser import parse_record
    db = Database(str(tmp_path / "t.db"))
    try:
        source_id = db.ensure_source("127.0.0.1", "receive", 9000,
                                     None, "Asia/Riyadh")
        raw = ("2026/12/26 10:42:08,00:03:24,12,0555000111,101,"
               "2026/12/26 10:42:20,12,0,0,1000251,0,E101,Reception,"
               "T14,,2026/12/26 10:45:47")
        result = parse_record(raw.encode(), "Asia/Riyadh")
        stored = db.ingest_frame(source_id, None, "uuid-1",
                                 "2026-12-26T07:45:47Z",
                                 raw.encode(), result, "1", "test")
        detail = db.call_detail(stored["leg_id"])
        assert detail["raw_record"] == raw
        assert "raw_payload" not in detail
    finally:
        db.close()
